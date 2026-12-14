"""Gemini Live API verbatim voice relay and strict push-to-talk commit guard (M8)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from google import genai
from google.genai import types

from backend.app.config import settings
from backend.app.services.model_errors import classify_model_error
from backend.app.services.work_order_approval import _normalize_phrase, expected_confirmation_phrase

logger = logging.getLogger(__name__)

READBACK_MISMATCH_WARNING = "Spoken text differed from the written plan, rely on the screen"
VOICE_APPROVAL_REFUSAL_TEXT = (
    "I can't approve work orders by voice. Please review the plan and approve on the screen."
)
_XML_TAG_RE = re.compile(r"<[^>]+>")
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_CRITICAL_TOKEN_RE = re.compile(r"\b(?:[a-z]+-\d+[a-z0-9-]*|\d+(?:\.\d+)?)\b", re.IGNORECASE)
_APPROVAL_INTENT_RE = re.compile(
    r"\b(?:confirm(?:ed|ing)?|approve(?:d|ing)?|yes\s+approve|yes\s+confirm|commit)\b",
    re.IGNORECASE,
)
_NOISE_TAG_RE = re.compile(
    r"(?:<[^>]*>|\[[^\]]*(?:noise|music|applause|laughter|silence|inaudible|background|singing|hum)[^\]]*\]"
    r"|\([^)]*(?:noise|music|applause|laughter|silence|inaudible|background|singing|hum)[^)]*\)"
    r"|[♪♫♩♬]+)",
    re.IGNORECASE,
)
_LATIN_OR_DIGIT_RE = re.compile(r"[A-Za-z0-9]")


def sanitize_voice_transcript(transcript: str) -> str:
    """Strip non-speech noise/music annotations emitted by ASR under loud background sound."""
    cleaned = _NOISE_TAG_RE.sub(" ", transcript or "")
    return " ".join(cleaned.split()).strip()


def is_likely_noise_hallucination(transcript: str) -> bool:
    """Return True when a voice transcript is empty or clearly a non-English noise hallucination.

    Under heavy factory noise or music, multilingual ASR often hallucinates short non-Latin
    fragments (e.g., Arabic, Korean, Hindi, Cyrillic, CJK). Rejecting transcripts that lack
    any recognizable Latin/alphanumeric speech prevents the downstream agent from switching
    languages on ambient noise while preserving short English replies (e.g., 'yes', 'K-402').
    """
    cleaned = sanitize_voice_transcript(transcript)
    if not cleaned:
        return True

    alpha_chars = [ch for ch in cleaned if ch.isalpha()]
    latin_or_digits = _LATIN_OR_DIGIT_RE.findall(cleaned)
    if not latin_or_digits:
        return True

    if alpha_chars:
        latin_alpha = sum(1 for ch in alpha_chars if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
        if latin_alpha / len(alpha_chars) < 0.5:
            return True

    return False


def is_voice_approval_attempt(transcript: str, active_wo_id: str | None = None) -> bool:
    """Return True if a voice transcript looks like an approval/confirmation attempt."""
    cleaned = transcript.strip()
    if not cleaned:
        return False
    if _APPROVAL_INTENT_RE.search(cleaned):
        return True
    if active_wo_id:
        norm_wo = active_wo_id.strip().lower()
        norm_wo_compact = norm_wo.replace("-", " ")
        lower = cleaned.lower()
        if norm_wo in lower or norm_wo_compact in lower:
            if any(w in lower for w in ("yes", "ok", "okay", "go ahead", "do it", "reserve", "book")):
                return True
    return False


def readback_matches(expected: str, spoken: str) -> bool:
    """Verify Live output transcription faithfully matches the backend READ_ALOUD text.

    Minor punctuation/case/SSML-tag differences are tolerated, but any altered number/code token
    (e.g. recovery minutes, part number, WO ID) or significant wording drift returns False.
    """
    clean_expected = _XML_TAG_RE.sub(" ", expected)
    clean_spoken = _XML_TAG_RE.sub(" ", spoken)
    exp_words = _WORD_RE.findall(clean_expected.lower())
    spk_words = _WORD_RE.findall(clean_spoken.lower())
    if not exp_words or not spk_words:
        return False
    if exp_words == spk_words:
        return True

    exp_critical = {t.lower() for t in _CRITICAL_TOKEN_RE.findall(clean_expected)}
    spk_critical = {t.lower() for t in _CRITICAL_TOKEN_RE.findall(clean_spoken)}
    if exp_critical != spk_critical:
        return False

    exp_set = set(exp_words)
    spk_set = set(spk_words)
    union = exp_set | spk_set
    overlap = len(exp_set & spk_set) / len(union) if union else 0.0
    return overlap >= 0.85

VERBATIM_RELAY_INSTRUCTION = (
    "You are a verbatim voice relay for C.O.R.E. (Contextual Operations & Recovery Engine). "
    "You have NO tools and must NEVER answer questions independently, invent facts, or alter "
    "part numbers, sensor readings, LOTO steps, or work order statuses. "
    "When given text inside <READ_ALOUD>...</READ_ALOUD> tags, read ONLY that exact text aloud "
    "from start to finish in the exact language of the text without stopping early, translating, "
    "or adding commentary."
)

VoicePhase = Literal["IDLE", "LISTENING", "SPEAKING_VERBATIM"]


DEFAULT_TRANSCRIPTION_LANGUAGE_CODES = ["en-US"]
DEFAULT_TRANSCRIPTION_VOCABULARY = [
    "C.O.R.E.",
    "CNC",
    "K-402",
    "E-914",
    "SKF-7014",
    "SR-402",
    "LOTO",
    "E-12",
    "spindle",
    "bearing",
    "work order",
]


def build_live_connect_config(*, include_transcription_hints: bool = False) -> types.LiveConnectConfig:
    """Build a tool-less, manual-PTT Gemini Live config with input/output transcription."""
    if include_transcription_hints:
        input_transcription = types.AudioTranscriptionConfig(
            language_codes=list(DEFAULT_TRANSCRIPTION_LANGUAGE_CODES),
            custom_vocabulary=list(DEFAULT_TRANSCRIPTION_VOCABULARY),
        )
    else:
        input_transcription = types.AudioTranscriptionConfig()

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        tools=[],
        system_instruction=types.Content(
            role="system",
            parts=[types.Part(text=VERBATIM_RELAY_INSTRUCTION)],
        ),
        input_audio_transcription=input_transcription,
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True),
        ),
    )


@dataclass
class VoiceTurnGuard:
    """Per-WebSocket-connection state enforcing verbatim relay and strict M7.1 voice commit rules.

    A fresh instance is created on every WebSocket connect/reconnect so stale transcripts or
    confirmation phrases from a prior connection can never be replayed.
    """

    connection_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    phase: VoicePhase = "IDLE"
    ptt_active: bool = False
    ptt_turn_id: int = 0
    last_committed_turn_id: int | None = None
    draft_readback_delivered_wo_id: str | None = None
    expected_readback_text: str | None = None
    readback_output_seen: bool = False
    last_transcript_connection_id: str | None = None

    def begin_ptt_turn(self) -> int:
        self.ptt_active = True
        self.ptt_turn_id += 1
        self.phase = "LISTENING"
        self.expected_readback_text = None
        self.readback_output_seen = False
        return self.ptt_turn_id

    def end_ptt_turn(self) -> int:
        self.ptt_active = False
        return self.ptt_turn_id

    def begin_verbatim_readback(
        self, draft_wo_id: str | None = None, expected_text: str | None = None
    ) -> None:
        self.phase = "SPEAKING_VERBATIM"
        self.expected_readback_text = expected_text.strip() if expected_text else None
        self.readback_output_seen = False
        if draft_wo_id:
            self.draft_readback_delivered_wo_id = draft_wo_id.strip().upper()

    def mark_readback_output_seen(self) -> None:
        if self.phase == "SPEAKING_VERBATIM":
            self.readback_output_seen = True

    def finish_verbatim_readback(self) -> None:
        if self.phase == "SPEAKING_VERBATIM":
            self.phase = "IDLE"
        self.expected_readback_text = None
        self.readback_output_seen = False

    def interrupt(self) -> None:
        self.phase = "IDLE"
        self.ptt_active = False
        self.expected_readback_text = None
        self.readback_output_seen = False

    def should_forward_live_audio(self) -> bool:
        """Only forward Live audio chunks when reading back a backend-generated reply."""
        return self.phase == "SPEAKING_VERBATIM"

    def mark_committed(self, turn_id: int) -> None:
        self.last_committed_turn_id = turn_id

    def should_attempt_voice_commit(
        self,
        *,
        transcript: str,
        transcript_source: Literal["input_transcription", "output_transcription", "model_output"],
        is_final: bool,
        is_ptt_turn: bool,
        turn_id: int,
        origin_connection_id: str,
        active_wo_id: str | None,
        active_wo_status: str | None,
    ) -> tuple[bool, str]:
        """Return (True, 'ready') ONLY if all M8 safety preconditions for voice commit hold."""
        if transcript_source != "input_transcription":
            return False, "transcript_not_user_input"
        if not is_final:
            return False, "transcript_not_final"
        if not is_ptt_turn or turn_id <= 0:
            return False, "not_push_to_talk_turn"
        if origin_connection_id != self.connection_id:
            return False, "stale_connection_replay"
        if self.last_committed_turn_id == turn_id:
            return False, "duplicate_turn_replay"
        if not active_wo_id or not active_wo_status:
            return False, "no_active_work_order"
        norm_wo = active_wo_id.strip().upper()
        if active_wo_status.strip().upper() != "DRAFT":
            return False, "work_order_not_draft"
        if self.draft_readback_delivered_wo_id != norm_wo:
            return False, "draft_readback_not_delivered"
        if _normalize_phrase(transcript) != _normalize_phrase(expected_confirmation_phrase(norm_wo)):
            return False, "phrase_does_not_match_confirmation"
        return True, "ready"


class LiveVoiceAdapter(Protocol):
    """Minimal async interface for a Gemini Live session (swappable with a fake in tests)."""

    async def __aenter__(self) -> LiveVoiceAdapter: ...

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None: ...

    async def send_activity_start(self) -> None: ...

    async def send_audio_pcm16k(self, pcm_bytes: bytes) -> None: ...

    async def send_activity_end(self) -> None: ...

    async def speak_verbatim(self, text: str) -> None: ...

    def receive_events(self) -> AsyncIterator[dict[str, Any]]: ...


class GeminiLiveVoiceAdapter:
    """Real google-genai Live API session adapter (16 kHz PCM uplink, 24 kHz PCM downlink).

    Uses a persistent Live session for 16 kHz push-to-talk input transcription and a clean,
    tool-less per-turn Live session for <READ_ALOUD> 24 kHz verbatim playback so Turn 2+
    audio is never blocked or corrupted by prior listening-turn state.
    """

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        self._model = (model or settings.gemini_live_model).strip()
        if api_key is not None and api_key.strip():
            self._api_keys = [api_key.strip()]
        else:
            self._api_keys = settings.gemini_api_keys or [settings.gemini_api_key.strip()]
        self._key_index = 0
        self._api_key = self._api_keys[0]
        self._client = genai.Client(api_key=self._api_key)
        self._cm: Any = None
        self._session: Any = None
        self._event_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._listen_task: asyncio.Task[None] | None = None
        self._speak_task: asyncio.Task[None] | None = None
        self._turn_audio_bytes: int = 0

    def _switch_to_fallback_key(self, exc: Exception) -> bool:
        """Advance to the fallback Gemini API key if available and the error is a Gemini API error."""
        if self._key_index + 1 >= len(self._api_keys):
            return False
        classified = classify_model_error(exc)
        if classified is None:
            return False
        self._key_index += 1
        self._api_key = self._api_keys[self._key_index]
        self._client = genai.Client(api_key=self._api_key)
        logger.warning(
            "Gemini Live primary API key failed (%s); switching to fallback API key.",
            classified.code,
        )
        return True

    async def __aenter__(self) -> GeminiLiveVoiceAdapter:
        use_hints = True
        while True:
            try:
                self._cm = self._client.aio.live.connect(
                    model=self._model,
                    config=build_live_connect_config(include_transcription_hints=use_hints),
                )
                self._session = await self._cm.__aenter__()
                self._listen_task = asyncio.create_task(self._pump_listen_session())
                return self
            except Exception as exc:
                self._cm = None
                self._session = None
                err_text = f"{type(exc).__name__}: {exc}".lower()
                if use_hints and ("1007" in err_text or "invalid" in err_text or "unsupported" in err_text):
                    logger.info(
                        "Gemini Live rejected transcription hints (%s); retrying with default AudioTranscriptionConfig.",
                        type(exc).__name__,
                    )
                    use_hints = False
                    continue
                if self._switch_to_fallback_key(exc):
                    continue
                raise

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.cancel_readback()
        if self._listen_task is not None:
            self._listen_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._listen_task
            self._listen_task = None
        if self._cm is not None:
            await self._cm.__aexit__(exc_type, exc, tb)
            self._cm = None
            self._session = None
        await self._event_queue.put(None)

    async def cancel_readback(self) -> None:
        if self._speak_task is not None and not self._speak_task.done():
            self._speak_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._speak_task
        self._speak_task = None

    async def send_activity_start(self) -> None:
        assert self._session is not None
        await self.cancel_readback()
        self._turn_audio_bytes = 0
        await self._session.send_realtime_input(activity_start=types.ActivityStart())

    async def send_audio_pcm16k(self, pcm_bytes: bytes) -> None:
        assert self._session is not None
        self._turn_audio_bytes += len(pcm_bytes)
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
        )

    async def send_activity_end(self) -> None:
        assert self._session is not None
        if self._turn_audio_bytes == 0:
            # Avoid Gemini Live 1007 error if user tapped and released before audio arrived
            await self._session.send_realtime_input(
                audio=types.Blob(data=b"\x00\x00" * 1600, mime_type="audio/pcm;rate=16000")
            )
        await self._session.send_realtime_input(activity_end=types.ActivityEnd())

    async def speak_verbatim(self, text: str) -> None:
        await self.cancel_readback()
        clean_text = text.strip()
        self._speak_task = asyncio.create_task(self._run_verbatim_readback(clean_text))

    async def _run_verbatim_readback(self, clean_text: str) -> None:
        prompts = [
            (
                "Read aloud verbatim without adding, omitting, or changing any content:\n"
                f"<READ_ALOUD>{clean_text}</READ_ALOUD>"
            ),
            f"Speak the exact text inside <READ_ALOUD>{clean_text}</READ_ALOUD> out loud now.",
        ]
        try:
            for attempt, prompt in enumerate(prompts):
                audio_chunks_sent = 0
                out_chunks: list[str] = []
                async with self._client.aio.live.connect(
                    model=self._model,
                    config=build_live_connect_config(),
                ) as speak_session:
                    await speak_session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=prompt)]),
                        turn_complete=True,
                    )
                    async for msg in speak_session.receive():
                        sc = getattr(msg, "server_content", None)
                        if sc is None:
                            continue
                        out_tr = getattr(sc, "output_transcription", None)
                        if out_tr and getattr(out_tr, "text", None):
                            out_chunks.append(out_tr.text)
                        model_turn = getattr(sc, "model_turn", None)
                        if model_turn and getattr(model_turn, "parts", None):
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    raw = inline.data
                                    b64 = (
                                        base64.b64encode(raw).decode("ascii")
                                        if isinstance(raw, (bytes, bytearray))
                                        else str(raw)
                                    )
                                    audio_chunks_sent += 1
                                    await self._event_queue.put(
                                        {
                                            "type": "audio_chunk",
                                            "data": b64,
                                            "mime_type": getattr(inline, "mime_type", None)
                                            or "audio/pcm;rate=24000",
                                        }
                                    )
                        if getattr(sc, "turn_complete", False):
                            break

                # If Gemini Live returned audio, forward output_transcript + turn_complete and stop.
                # If it returned 0 audio bytes (e.g. text-only <speak> glitch), retry once.
                if audio_chunks_sent > 0 or attempt == len(prompts) - 1:
                    for chunk in out_chunks:
                        await self._event_queue.put({"type": "output_transcript", "text": chunk})
                    await self._event_queue.put({"type": "turn_complete"})
                    return
        except asyncio.CancelledError:
            return
        except Exception as exc:
            if self._switch_to_fallback_key(exc):
                await self._run_verbatim_readback(clean_text)
                return
            await self._event_queue.put({"type": "live_error", "error": exc})

    async def _pump_listen_session(self) -> None:
        try:
            while self._session is not None:
                got_any = False
                async for msg in self._session.receive():
                    got_any = True
                    sc = getattr(msg, "server_content", None)
                    if sc is None:
                        continue

                    in_tr = getattr(sc, "input_transcription", None)
                    if in_tr and getattr(in_tr, "text", None):
                        await self._event_queue.put(
                            {
                                "type": "input_transcript",
                                "text": in_tr.text,
                                "is_final": bool(getattr(in_tr, "finished", False)),
                            }
                        )

                    interim_tr = getattr(sc, "interim_input_transcription", None)
                    if interim_tr and getattr(interim_tr, "text", None):
                        await self._event_queue.put(
                            {
                                "type": "input_transcript",
                                "text": interim_tr.text,
                                "is_final": False,
                            }
                        )

                    if getattr(sc, "turn_complete", False):
                        await self._event_queue.put({"type": "listen_turn_complete"})
                if not got_any:
                    break
        except asyncio.CancelledError:
            return
        except Exception as exc:
            await self._event_queue.put({"type": "live_error", "error": exc})

    async def receive_events(self) -> AsyncIterator[dict[str, Any]]:
        if getattr(self, "_listen_task", None) is None and self._session is not None:
            # Direct single-session mode (used by unit tests constructing adapter via __new__)
            while self._session is not None:
                got_any = False
                async for msg in self._session.receive():
                    got_any = True
                    sc = getattr(msg, "server_content", None)
                    if sc is None:
                        continue
                    if getattr(sc, "interrupted", False):
                        yield {"type": "interrupted"}
                    in_tr = getattr(sc, "input_transcription", None)
                    if in_tr and getattr(in_tr, "text", None):
                        yield {
                            "type": "input_transcript",
                            "text": in_tr.text,
                            "is_final": bool(getattr(in_tr, "finished", False)),
                        }
                    interim_tr = getattr(sc, "interim_input_transcription", None)
                    if interim_tr and getattr(interim_tr, "text", None):
                        yield {
                            "type": "input_transcript",
                            "text": interim_tr.text,
                            "is_final": False,
                        }
                    out_tr = getattr(sc, "output_transcription", None)
                    if out_tr and getattr(out_tr, "text", None):
                        yield {"type": "output_transcript", "text": out_tr.text}
                    model_turn = getattr(sc, "model_turn", None)
                    if model_turn and getattr(model_turn, "parts", None):
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                raw = inline.data
                                b64 = (
                                    base64.b64encode(raw).decode("ascii")
                                    if isinstance(raw, (bytes, bytearray))
                                    else str(raw)
                                )
                                yield {
                                    "type": "audio_chunk",
                                    "data": b64,
                                    "mime_type": getattr(inline, "mime_type", None)
                                    or "audio/pcm;rate=24000",
                                }
                    if getattr(sc, "turn_complete", False):
                        yield {"type": "turn_complete"}
                if not got_any:
                    break
            return

        while True:
            item = await self._event_queue.get()
            if item is None:
                return
            if item.get("type") == "live_error":
                raise item["error"]
            yield item


def create_live_voice_adapter() -> LiveVoiceAdapter:
    """Factory for the Live voice adapter (overridable in tests)."""
    return GeminiLiveVoiceAdapter()
