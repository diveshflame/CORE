"""Small Retriever interface so local manual search can be swapped for Vertex AI / Agent Platform in M9."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class Passage:
    """Single retrieved passage from a technical manual or SOP."""

    source_id: str
    title: str
    page: int
    content: str
    score: float
    machine: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Retriever(Protocol):
    """Minimal retrieval interface for manuals and SOPs."""

    def search(self, query: str, machine: str | None = None, top_k: int = 3) -> list[Passage]: ...


class StubManualRetriever:
    """Lightweight fallback retriever used before M3 PDF indexing is registered."""

    _DOCS: list[Passage] = [
        Passage(
            source_id="MAN-K402-E914",
            title="CNC K-402 Maintenance Manual — Alarm E-914 Spindle Inverter Overcurrent",
            page=42,
            content=(
                "Alarm E-914 indicates spindle inverter instantaneous overcurrent (>48 A). "
                "When paired with vibration >4.5 mm/s and bearing temp >90 C, inspect front spindle "
                "ceramic bearing pack SKF-7014 and Viton seal SR-402."
            ),
            score=0.95,
            machine="K-402",
        ),
        Passage(
            source_id="LOTO-E-12",
            title="SOP LOTO E-12 — CNC K-Series Spindle Lockout/Tagout",
            page=1,
            content=(
                "Procedure E-12: Isolate main 480V disconnect, lock and tag breaker, bleed pneumatic "
                "spindle clamping line, wait 5 minutes for inverter DC bus discharge, and complete "
                "zero-energy verification before touching spindle cartridge."
            ),
            score=0.92,
            machine="K-402",
        ),
    ]

    def search(self, query: str, machine: str | None = None, top_k: int = 3) -> list[Passage]:
        terms = [t for t in query.lower().split() if len(t) > 1]
        scored: list[tuple[float, Passage]] = []
        for doc in self._DOCS:
            haystack = f"{doc.source_id} {doc.title} {doc.content}".lower()
            hits = sum(1 for t in terms if t in haystack)
            machine_bonus = 0.2 if (machine and doc.machine and machine.upper() == doc.machine.upper()) else 0.0
            if hits > 0 or machine_bonus > 0:
                score = round(min(1.0, 0.5 + 0.1 * hits + machine_bonus), 3)
                scored.append(
                    (
                        score,
                        Passage(
                            source_id=doc.source_id,
                            title=doc.title,
                            page=doc.page,
                            content=doc.content,
                            score=score,
                            machine=doc.machine,
                        ),
                    )
                )
        scored.sort(key=lambda item: item[0], reverse=True)
        return [p for _, p in scored[:top_k]]


_active_retriever: Retriever | None = None


def set_retriever(retriever: Retriever | None) -> None:
    """Override the active Retriever instance (used by M3 local retriever or M9 cloud retriever)."""
    global _active_retriever
    _active_retriever = retriever


def get_retriever() -> Retriever:
    """Return the configured Retriever instance."""
    global _active_retriever
    if _active_retriever is None:
        _active_retriever = StubManualRetriever()
    return _active_retriever
