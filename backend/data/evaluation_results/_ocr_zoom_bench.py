"""See whether a lower render zoom makes the RapidOCR call faster.

One engine. Text is compared with zoom 2. This does not change production.
"""

import json
import sys
import tempfile
import time
from pathlib import Path

import pymupdf
from rapidocr import RapidOCR

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.figure_ocr import _worth_ocr


ROOT = Path(__file__).resolve().parents[1] / "pdf_files"
TARGETS = [("sample.pdf", 6), ("meridian.pdf", 4)]
ZOOMS = [2, 1.5, 1]
OUT = Path(__file__).resolve().parent / "milestone1_ocr_zoom.json"


def signature(result):
    return tuple(result.txts or []), tuple(round(float(score), 6) for score in (result.scores or []))


def main():
    engine = RapidOCR()
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        for zoom in ZOOMS:
            for name, page_number in TARGETS:
                document = pymupdf.open(ROOT / name)
                page = document[page_number - 1]
                assert _worth_ocr(page)
                t0 = time.perf_counter()
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                render_s = time.perf_counter() - t0
                path = directory / f"{name}-z{zoom}-p{page_number}.png"
                t0 = time.perf_counter()
                pixmap.save(path)
                png_s = time.perf_counter() - t0
                document.close()
                engine(str(path))
                t0 = time.perf_counter()
                result = engine(str(path))
                engine_s = time.perf_counter() - t0
                txts, scores = signature(result)
                elapse = getattr(result, "elapse_list", None)
                rows.append(
                    {
                        "zoom": zoom,
                        "pdf": name,
                        "page_number": page_number,
                        "width": pixmap.width,
                        "height": pixmap.height,
                        "render_s": render_s,
                        "png_s": png_s,
                        "engine_s": engine_s,
                        "elapse_det_cls_rec_s": [float(item) for item in elapse] if elapse else None,
                        "text_count": len(txts),
                        "txts": txts,
                        "scores": scores,
                    }
                )
                print(
                    f"zoom {zoom} {name} p{page_number} {pixmap.width}x{pixmap.height} "
                    f"render {render_s:.3f} png {png_s:.3f} engine {engine_s:.3f} "
                    f"texts {len(txts)}",
                    flush=True,
                )
    baseline = {(row["pdf"], row["page_number"]): row for row in rows if row["zoom"] == 2}
    summary = []
    for row in rows:
        base = baseline[(row["pdf"], row["page_number"])]
        summary.append(
            {
                "zoom": row["zoom"],
                "pdf": row["pdf"],
                "page_number": row["page_number"],
                "width": row["width"],
                "height": row["height"],
                "render_s": row["render_s"],
                "png_s": row["png_s"],
                "engine_s": row["engine_s"],
                "elapse_det_cls_rec_s": row["elapse_det_cls_rec_s"],
                "text_count": row["text_count"],
                "baseline_text_count": base["text_count"],
                "text_match": row["txts"] == base["txts"],
            }
        )
    OUT.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
