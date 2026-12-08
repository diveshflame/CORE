"""Local PDF manual retriever behind the Retriever interface.

Extracts text per page from PDFs in data/manuals/, optionally computes Gemini
embeddings (cached in memory) when GEMINI_API_KEY is available, and ranks
passages with a hybrid semantic + lexical score so exact fault codes (E-914)
and safety procedures (LOTO E-12) retrieve reliably.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from backend.tools.retrieval.base import Passage

try:
    from backend.app.config import settings
except ModuleNotFoundError:
    from app.config import settings

DEFAULT_MANUALS_DIR = Path(__file__).resolve().parents[3] / "data" / "manuals"
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _tokenize(text: str) -> list[str]:
    lower = text.lower()
    tokens = _TOKEN_RE.findall(lower)
    # Also split hyphenated codes like "e-914" or "skf-7014" into parts while keeping the full token.
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if "-" in tok:
            expanded.extend(part for part in tok.split("-") if part)
    return expanded


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass
class _IndexedChunk:
    source_id: str
    title: str
    page: int
    content: str
    machines: list[str]
    tokens: list[str]
    token_set: set[str]
    embedding: list[float] | None = None


class LocalManualRetriever:
    """PDF text extraction + optional Gemini embeddings retriever over data/manuals/."""

    def __init__(
        self,
        manuals_dir: Path | None = None,
        use_embeddings: bool = True,
    ) -> None:
        self._manuals_dir = manuals_dir or DEFAULT_MANUALS_DIR
        self._use_embeddings = use_embeddings
        self._chunks: list[_IndexedChunk] = []
        self._idf: dict[str, float] = {}
        self._embeddings_ready = False
        self._embeddings_failed = False
        self._load_pdfs()

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def _load_manifest(self) -> dict[str, dict[str, Any]]:
        manifest_path = self._manuals_dir / "manifest.json"
        if not manifest_path.exists():
            return {}
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        return {entry["filename"]: entry for entry in entries}

    def _load_pdfs(self) -> None:
        if not self._manuals_dir.exists():
            return
        manifest = self._load_manifest()
        chunks: list[_IndexedChunk] = []

        for pdf_path in sorted(self._manuals_dir.glob("*.pdf")):
            meta = manifest.get(pdf_path.name, {})
            source_id = meta.get("source_id", pdf_path.stem.upper())
            title = meta.get("title", pdf_path.stem.replace("-", " "))
            machines = [m.upper() for m in meta.get("machines", [])]

            reader = PdfReader(str(pdf_path))
            for idx, page in enumerate(reader.pages, start=1):
                raw_text = (page.extract_text() or "").strip()
                if not raw_text:
                    continue
                searchable = f"{source_id} {title} {raw_text}"
                tokens = _tokenize(searchable)
                chunks.append(
                    _IndexedChunk(
                        source_id=source_id,
                        title=title,
                        page=idx,
                        content=raw_text,
                        machines=machines,
                        tokens=tokens,
                        token_set=set(tokens),
                    )
                )

        self._chunks = chunks
        n_docs = max(1, len(chunks))
        df: dict[str, int] = {}
        for chunk in chunks:
            for tok in chunk.token_set:
                df[tok] = df.get(tok, 0) + 1
        self._idf = {tok: math.log((n_docs + 1) / (freq + 1)) + 1.0 for tok, freq in df.items()}

    def _embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        if not self._use_embeddings:
            return None
        api_keys = settings.gemini_api_keys
        if not api_keys:
            return None
        from google import genai

        for api_key in api_keys:
            try:
                client = genai.Client(api_key=api_key)
                response = client.models.embed_content(
                    model=settings.gemini_embedding_model,
                    contents=texts,
                )
                vectors = [list(emb.values) for emb in (response.embeddings or [])]
                if len(vectors) == len(texts):
                    return vectors
            except Exception:
                continue
        return None

    def _ensure_chunk_embeddings(self) -> None:
        if self._embeddings_ready or self._embeddings_failed or not self._chunks:
            return
        texts = [f"{c.source_id} {c.title}\n{c.content}" for c in self._chunks]
        vectors = self._embed_texts(texts)
        if vectors is None:
            self._embeddings_failed = True
            return
        for chunk, vec in zip(self._chunks, vectors):
            chunk.embedding = vec
        self._embeddings_ready = True

    def _lexical_score(self, query: str, query_tokens: list[str], chunk: _IndexedChunk) -> float:
        if not query_tokens:
            return 0.0
        unique_q = list(dict.fromkeys(query_tokens))
        total_weight = sum(self._idf.get(tok, 1.0) for tok in unique_q)
        if total_weight == 0.0:
            return 0.0

        matched_weight = 0.0
        for tok in unique_q:
            if tok in chunk.token_set:
                tf = chunk.tokens.count(tok)
                matched_weight += self._idf.get(tok, 1.0) * (1.0 + 0.15 * min(tf - 1, 5))

        base = min(1.0, matched_weight / total_weight)

        # Exact phrase / fault-code bonus (e.g. "e-914", "lockout/tagout", "loto")
        q_lower = query.lower().strip()
        haystack = f"{chunk.source_id} {chunk.title} {chunk.content}".lower()
        phrase_bonus = 0.25 if (len(q_lower) >= 4 and q_lower in haystack) else 0.0
        code_tokens = [t for t in unique_q if "-" in t]
        code_bonus = 0.2 if any(ct in haystack for ct in code_tokens) else 0.0

        return base + phrase_bonus + code_bonus

    def search(self, query: str, machine: str | None = None, top_k: int = 3) -> list[Passage]:
        if not self._chunks:
            return []

        query_tokens = _tokenize(query)
        norm_machine = machine.strip().upper() if machine else None

        self._ensure_chunk_embeddings()
        query_vec: list[float] | None = None
        if self._embeddings_ready:
            vecs = self._embed_texts([query])
            query_vec = vecs[0] if vecs else None

        scored: list[tuple[float, _IndexedChunk]] = []
        for chunk in self._chunks:
            lex = self._lexical_score(query, query_tokens, chunk)
            sem = _cosine_similarity(query_vec, chunk.embedding) if (query_vec and chunk.embedding) else 0.0
            combined = (0.55 * lex + 0.45 * max(0.0, sem)) if query_vec else lex

            if norm_machine and chunk.machines:
                if norm_machine in chunk.machines:
                    combined += 0.12
                else:
                    combined -= 0.10

            if combined > 0.05:
                scored.append((combined, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            Passage(
                source_id=chunk.source_id,
                title=chunk.title,
                page=chunk.page,
                content=chunk.content,
                score=round(min(1.0, raw_score), 4),
                machine=chunk.machines[0] if chunk.machines else None,
            )
            for raw_score, chunk in scored[:top_k]
        ]
