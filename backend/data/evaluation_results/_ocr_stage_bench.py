"""One-shot stage timing for figure OCR. Does not change production code.

Times RapidOCR construction, first-call model load, pixmap render, PNG write,
and the engine call. The engine's own det/cls/rec elapse is recorded too.
"""

import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pymupdf
from rapidocr import RapidOCR

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.figure_ocr import RENDER_ZOOM, _worth_ocr


PDFS = [
    Path(__file__).resolve().parents[1] / "pdf_files" / "sample.pdf",
    Path(__file__).resolve().parents[1] / "pdf_files" / "meridian.pdf",
]
OUT = Path(__file__).resolve().parent / "milestone1_ocr_stages.json"


def main():
    started = time.perf_counter()
    t0 = time.perf_counter()
    engine = RapidOCR()
    init_s = time.perf_counter() - t0
    print(f"rapidocr_init_s {init_s:.4f}", flush=True)

    tiny = np.full((64, 320, 3), 255, dtype=np.uint8)
    t0 = time.perf_counter()
    engine(tiny)
    model_load_s = time.perf_counter() - t0
    print(f"first_call_model_load_s {model_load_s:.4f}", flush=True)

    documents = []
    for pdf in PDFS:
        document = pymupdf.open(pdf)
        pages = []
        print(f"pdf {pdf.name} pages {document.page_count}", flush=True)
        for page in document:
            page_number = page.number + 1
            selected = bool(_worth_ocr(page))
            if not selected:
                pages.append({"page_number": page_number, "selected": False})
                continue
            t0 = time.perf_counter()
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM))
            render_s = time.perf_counter() - t0
            with tempfile.TemporaryDirectory() as directory:
                image_path = Path(directory) / "page.png"
                t0 = time.perf_counter()
                pixmap.save(image_path)
                png_s = time.perf_counter() - t0
                png_bytes = image_path.stat().st_size
                t0 = time.perf_counter()
                result = engine(str(image_path))
                engine_s = time.perf_counter() - t0
            elapse = getattr(result, "elapse_list", None)
            elapse = [float(item) for item in elapse] if elapse else None
            row = {
                "page_number": page_number,
                "selected": True,
                "width": pixmap.width,
                "height": pixmap.height,
                "channels": pixmap.n,
                "png_bytes": png_bytes,
                "render_s": render_s,
                "png_s": png_s,
                "engine_s": engine_s,
                "elapse_det_cls_rec_s": elapse,
                "text_count": len(result.txts or []),
            }
            pages.append(row)
            print(
                f"  page {page_number} render {render_s:.3f} png {png_s:.3f} "
                f"engine {engine_s:.3f} elapse {elapse} texts {row['text_count']}",
                flush=True,
            )
        selected_rows = [row for row in pages if row.get("selected")]
        documents.append(
            {
                "name": pdf.name,
                "page_count": document.page_count,
                "selected_pages": [row["page_number"] for row in selected_rows],
                "render_s": sum(row["render_s"] for row in selected_rows),
                "png_s": sum(row["png_s"] for row in selected_rows),
                "engine_s": sum(row["engine_s"] for row in selected_rows),
                "pages": pages,
            }
        )
        document.close()

    payload = {
        "render_zoom": RENDER_ZOOM,
        "rapidocr_init_s": init_s,
        "first_call_model_load_s": model_load_s,
        "note": (
            "Constructor does not load ONNX models. first_call_model_load_s is a "
            "64x320 white image. Page engine times are after that load. "
            "elapse_det_cls_rec_s is RapidOCR's own detector, classifier, recognizer."
        ),
        "documents": documents,
        "wall_s": time.perf_counter() - started,
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}", flush=True)
    print(
        json.dumps(
            {
                "rapidocr_init_s": init_s,
                "first_call_model_load_s": model_load_s,
                "documents": [
                    {
                        "name": item["name"],
                        "selected_pages": item["selected_pages"],
                        "render_s": item["render_s"],
                        "png_s": item["png_s"],
                        "engine_s": item["engine_s"],
                    }
                    for item in documents
                ],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
