"""Time production supplement_figures on a cold cache and on the next call.

Uses the real extracted page text. Does not change production data.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.figure_ocr import clear_ocr_cache, supplement_figures
from app.services.pdf_service import extract_pdf


ROOT = Path(__file__).resolve().parents[1] / "pdf_files"
OUT = Path(__file__).resolve().parent / "milestone1_ocr_cache_benchmark.json"
PDFS = ["sample.pdf", "meridian.pdf"]


def summarize(chunks):
    pages = [int(chunk.metadata["page_number"]) for chunk in chunks]
    page4 = [chunk.page_content for chunk in chunks if int(chunk.metadata["page_number"]) == 4]
    return {
        "chunks": len(chunks),
        "pages": pages,
        "page4_contains_prefix": any("prefix" in text.lower() for text in page4),
        "source_types": sorted({chunk.metadata.get("source_type") for chunk in chunks}),
    }


def main():
    clear_ocr_cache()
    documents = []
    for name in PDFS:
        path = ROOT / name
        t0 = time.perf_counter()
        pages = extract_pdf(str(path))
        extract_s = time.perf_counter() - t0
        print(f"{name} extract {extract_s:.3f}s pages {len(pages)}", flush=True)
        t0 = time.perf_counter()
        first = supplement_figures(str(path), pages, "bench-first")
        first_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        second = supplement_figures(str(path), pages, "bench-second")
        cached_s = time.perf_counter() - t0
        first_summary = summarize(first)
        second_summary = summarize(second)
        same_text = [a.page_content for a in first] == [b.page_content for b in second]
        isolated = all(chunk.metadata["document_id"] == "bench-second" for chunk in second)
        row = {
            "name": name,
            "extract_s": extract_s,
            "first_ocr_s": first_s,
            "cached_ocr_s": cached_s,
            "first": first_summary,
            "cached": second_summary,
            "cached_text_matches_first": same_text,
            "cached_document_id_isolated": isolated,
        }
        documents.append(row)
        print(
            f"{name} first_ocr {first_s:.3f}s cached_ocr {cached_s:.3f}s "
            f"chunks {first_summary['chunks']} pages {first_summary['pages']} "
            f"prefix {first_summary['page4_contains_prefix']}",
            flush=True,
        )
    OUT.write_text(json.dumps({"documents": documents}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}", flush=True)


if __name__ == "__main__":
    main()
