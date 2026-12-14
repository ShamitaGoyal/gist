"""Figure OCR skips plain pages, keeps figure text, and caches by file bytes.

Run from the backend directory:

    python3 tests/test_figure_ocr.py
"""

import sys
import tempfile
from pathlib import Path

import chromadb
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.services.figure_ocr as figure_ocr
from app.services.bm25_service import BM25Service
from app.services.figure_ocr import (
    _render_line,
    _worth_ocr,
    clear_ocr_cache,
    supplement_figures,
)
from app.services.vector_store import VectorStore
from langchain_core.documents import Document


ZEBRA = (
    "The zebra token sits beside the river on this alpha figure page "
    "and stays visible in the diagram."
)
COPPER = (
    "The copper token sits beside the mountain on this beta figure page "
    "and stays visible in the diagram."
)


class CountingEngine:
    calls = 0

    def __init__(self):
        CountingEngine.calls += 1
        self._engine = ORIGINAL_ENGINE()

    def __call__(self, image):
        return self._engine(image)


ORIGINAL_ENGINE = figure_ocr.RapidOCR


def use_counting_engine():
    CountingEngine.calls = 0
    clear_ocr_cache()
    figure_ocr.RapidOCR = CountingEngine


def restore_engine():
    figure_ocr.RapidOCR = ORIGINAL_ENGINE
    clear_ocr_cache()


def write_text_pdf(path):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "This page is ordinary body text about rivers and has no figure.",
        fontsize=12,
    )
    document.save(path)
    document.close()


def write_figure_pdf(path, label):
    """Page 1 is body text. Page 2 is an image of label, with no text layer."""

    source = pymupdf.open()
    source_page = source.new_page(width=900, height=500)
    source_page.insert_textbox(
        pymupdf.Rect(40, 140, 860, 360),
        label,
        fontsize=28,
        fontname="helv",
        align=1,
    )
    pixmap = source_page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    source.close()

    document = pymupdf.open()
    body = document.new_page()
    body.insert_text(
        (72, 72),
        "This page is ordinary body text about rivers and has no figure.",
        fontsize=12,
    )
    figure = document.new_page()
    figure.insert_image(figure.rect, pixmap=pixmap)
    document.save(path)
    document.close()


def page_inputs():
    return [
        {
            "page_number": 1,
            "text": "This page is ordinary body text about rivers and has no figure.",
        },
        {"page_number": 2, "text": ""},
    ]


def test_plain_page_is_skipped():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Only a paragraph.", fontsize=12)
    assert _worth_ocr(page) is False
    document.close()

    directory = Path(tempfile.mkdtemp())
    path = directory / "plain.pdf"
    write_text_pdf(path)
    use_counting_engine()
    try:
        chunks = supplement_figures(
            str(path),
            [{"page_number": 1, "text": "Only a paragraph."}],
            "plain-doc",
        )
    finally:
        restore_engine()
    assert chunks == []
    assert CountingEngine.calls == 0
    print("Plain page skipped before OCR.")


def test_drawing_figure_is_selected():
    document = pymupdf.open()
    page = document.new_page()
    for index in range(60):
        page.draw_rect(pymupdf.Rect(20 + index, 40, 40 + index, 80), color=(0, 0, 0))
    assert _worth_ocr(page) is True
    document.close()
    print("A drawing-heavy page stays selected.")


def test_figure_page_chunk_is_searchable_and_cached():
    directory = Path(tempfile.mkdtemp())
    path = directory / "figure.pdf"
    write_figure_pdf(path, ZEBRA)
    use_counting_engine()
    try:
        first = supplement_figures(str(path), page_inputs(), "doc-a")
        calls_after_first = CountingEngine.calls
        second = supplement_figures(str(path), page_inputs(), "doc-b")
        calls_after_second = CountingEngine.calls
    finally:
        restore_engine()

    assert len(first) == 1, first
    chunk = first[0]
    assert chunk.metadata["page_number"] == 2
    assert chunk.metadata["source_type"] == "ocr_figure"
    assert chunk.metadata["document_id"] == "doc-a"
    assert "zebra" in chunk.page_content.lower(), chunk.page_content
    assert calls_after_first == 1

    assert len(second) == 1
    assert second[0].page_content == chunk.page_content
    assert second[0].metadata["document_id"] == "doc-b"
    assert second[0].metadata["page_number"] == 2
    assert calls_after_second == calls_after_first
    print("Figure page kept page 2, and the same bytes did not run OCR again.")

    decoy = Document(
        page_content="This page is ordinary body text about rivers and has no figure.",
        metadata={
            "document_id": "doc-a",
            "chunk_index": 0,
            "page_number": 1,
            "source_type": "pdf_extraction",
        },
    )
    stored = Document(
        page_content=chunk.page_content,
        metadata={**chunk.metadata, "chunk_index": 1},
    )
    hits = BM25Service([decoy, stored]).search("zebra token")
    assert hits
    assert hits[0].metadata["source_type"] == "ocr_figure"
    assert int(hits[0].metadata["page_number"]) == 2
    print("OCR chunk is the lexical hit for the figure words.")

    store = VectorStore(
        client=chromadb.EphemeralClient(),
        collection_name="figure_ocr_cache_test",
    )
    other = Document(
        page_content="Other paper stays put.",
        metadata={
            "document_id": "other",
            "chunk_index": 0,
            "page_number": 1,
            "source_type": "pdf_extraction",
            "section_headings": "Notes",
        },
    )
    store.add_documents([other], [[0.2, 0.2, 0.2]])
    embedding = [[0.1, 0.2, 0.3]]
    store.replace_document([stored], embedding)
    store.replace_document([stored], embedding)
    rows = store.documents_for("doc-a")
    assert len(rows) == 1
    assert rows[0].metadata["source_type"] == "ocr_figure"
    assert int(rows[0].metadata["page_number"]) == 2
    assert len(store.documents_for("other")) == 1
    print("Replacing the same OCR chunk did not duplicate it.")


def test_changed_bytes_do_not_reuse_cache():
    directory = Path(tempfile.mkdtemp())
    path = directory / "figure.pdf"
    write_figure_pdf(path, ZEBRA)
    use_counting_engine()
    try:
        first = supplement_figures(str(path), page_inputs(), "doc-a")
        write_figure_pdf(path, COPPER)
        second = supplement_figures(str(path), page_inputs(), "doc-a")
        calls = CountingEngine.calls
    finally:
        restore_engine()

    assert len(first) == 1 and "zebra" in first[0].page_content.lower()
    assert len(second) == 1, second
    assert "zebra" not in second[0].page_content.lower(), second[0].page_content
    assert "copper" in second[0].page_content.lower(), second[0].page_content
    assert calls == 2
    print("Changed PDF bytes produced a new OCR result.")


def test_markers_stay_on_low_confidence_and_code():
    box = [[80, 400], [200, 400], [200, 430], [80, 430]]
    uncertain = _render_line(box, "widget", 0.5, 1000, 1000, "")
    assert uncertain == "[unverified OCR code] [uncertain: widget]"
    certain = _render_line(box, "widget", 0.95, 1000, 1000, "already has widget")
    assert certain is None
    print("Uncertainty and unverified-code markers are unchanged.")


def main():
    test_plain_page_is_skipped()
    test_drawing_figure_is_selected()
    test_markers_stay_on_low_confidence_and_code()
    test_figure_page_chunk_is_searchable_and_cached()
    test_changed_bytes_do_not_reuse_cache()
    print("Passed.")


if __name__ == "__main__":
    main()
