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


_active_retriever: Retriever | None = None


def set_retriever(retriever: Retriever | None) -> None:
    """Override the active Retriever instance (used in tests or M9 cloud retriever)."""
    global _active_retriever
    _active_retriever = retriever


def get_retriever() -> Retriever:
    """Return the configured Retriever instance (defaults to LocalManualRetriever)."""
    global _active_retriever
    if _active_retriever is None:
        from backend.tools.retrieval.local import LocalManualRetriever

        _active_retriever = LocalManualRetriever()
    return _active_retriever
