"""Agent tool: search equipment manuals and SOPs via the configured Retriever."""

from __future__ import annotations

from typing import Any

from backend.tools.retrieval import get_retriever


def search_manuals(query: str, machine: str | None = None, top_k: int = 3) -> dict[str, Any]:
    """Search equipment manuals and safety SOPs for troubleshooting or LOTO procedures.

    Args:
        query: Natural-language search query, alarm code (e.g. "E-914"), or procedure name (e.g. "LOTO E-12").
        machine: Optional machine identifier (e.g. "K-402") to prioritize matching manuals.
        top_k: Maximum number of passages to return (1 to 10).

    Returns:
        Dictionary containing matching passages with source_id, title, page, content, and score.
    """
    k = max(1, min(int(top_k), 10))
    retriever = get_retriever()
    passages = retriever.search(query=query, machine=machine, top_k=k)
    return {
        "query": query,
        "machine": machine,
        "count": len(passages),
        "passages": [p.to_dict() for p in passages],
        "sources": [p.source_id for p in passages],
    }
