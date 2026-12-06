"""Tests for M3 PDF manuals and LocalManualRetriever."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from backend.tools.retrieval import LocalManualRetriever, set_retriever
from backend.tools.search_manuals import search_manuals

MANUALS_DIR = Path(__file__).resolve().parents[1] / "data" / "manuals"


def test_sample_pdf_manuals_exist_and_are_readable() -> None:
    pdfs = sorted(MANUALS_DIR.glob("*.pdf"))
    assert len(pdfs) >= 3
    for pdf_path in pdfs:
        reader = PdfReader(str(pdf_path))
        assert len(reader.pages) >= 1
        extracted = "\n".join((p.extract_text() or "") for p in reader.pages)
        assert len(extracted.strip()) > 100


def test_retrieval_e914_spindle_overcurrent() -> None:
    retriever = LocalManualRetriever(use_embeddings=False)
    set_retriever(retriever)
    try:
        result = search_manuals("E-914 spindle overcurrent", machine="K-402", top_k=3)
        assert result["count"] >= 1
        top = result["passages"][0]
        assert top["source_id"] == "MAN-K402-E914"
        assert top["page"] == 2
        assert "E-914" in top["content"]
        assert "SKF-7014" in top["content"]
        assert "MAN-K402-E914" in result["sources"]
    finally:
        set_retriever(None)


def test_retrieval_lockout_tagout_returns_loto_e12() -> None:
    retriever = LocalManualRetriever(use_embeddings=False)
    set_retriever(retriever)
    try:
        result = search_manuals("lockout tagout", machine="K-402", top_k=3)
        assert result["count"] >= 1
        top = result["passages"][0]
        assert top["source_id"] == "LOTO-E-12"
        assert "E-12" in top["title"] or "E-12" in top["content"]
        assert "LOTO-E-12" in result["sources"]
    finally:
        set_retriever(None)


def test_retrieval_bearing_replacement_procedure() -> None:
    retriever = LocalManualRetriever(use_embeddings=False)
    set_retriever(retriever)
    try:
        result = search_manuals("SKF-7014 ceramic bearing replacement torque 72 Nm PUL-402", machine="K-402")
        assert result["count"] >= 1
        source_ids = [p["source_id"] for p in result["passages"]]
        assert "SOP-BRG-7014" in source_ids
    finally:
        set_retriever(None)
