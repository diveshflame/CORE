"""Retrieval interfaces and implementations for equipment manuals and SOPs."""

from backend.tools.retrieval.base import Passage, Retriever, get_retriever, set_retriever
from backend.tools.retrieval.local import LocalManualRetriever

__all__ = [
    "LocalManualRetriever",
    "Passage",
    "Retriever",
    "get_retriever",
    "set_retriever",
]
