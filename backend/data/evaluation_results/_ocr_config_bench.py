"""Compare RapidOCR settings on two slow pages. One engine at a time."""

import gc
import json
import sys
import tempfile
import time
from pathlib import Path

import pymupdf
from rapidocr import RapidOCR

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.figure_ocr import RENDER_ZOOM, _worth_ocr


ROOT = Path(__file__).resolve().parents[1] / "pdf_files"
TARGETS = [("sample.pdf", 6), ("meridian.pdf", 4)]
OUT = Path(__file__).resolve().parent / "milestone1_ocr_configs.json"

CONFIGS = [
    ("default", None),
    ("intra4", {"EngineConfig.onnxruntime.intra_op_num_threads": 4}),
    (
        "intra4_inter1",
        {
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        },
    ),
    ("intra2", {"EngineConfig.onnxruntime.intra_op_num_threads": 2}),
    ("batch16", {"Rec.rec_batch_num": 16}),
    (
        "intra4_batch16",
        {
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            "Rec.rec_batch_num": 16,
        },
    ),
]


def render_targets(directory):
    images = {}
    for name, page_number in TARGETS:
        document = pymupdf.open(ROOT / name)
        page = document[page_number - 1]
        assert _worth_ocr(page)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM))
        path = Path(directory) / f"{name}-p{page_number}.png"
        pixmap.save(path)
        images[(name, page_number)] = str(path)
        document.close()
        print(f"rendered {name} page {page_number} {pixmap.width}x{pixmap.height}", flush=True)
    return images


def signature(result):
    txts = tuple(result.txts or [])
    scores = tuple(float(score) for score in (result.scores or []))
    return txts, scores


def run_config(label, params, images):
    print(f"config {label}", flush=True)
    t0 = time.perf_counter()
    engine = RapidOCR(params=params) if params else RapidOCR()
    init_s = time.perf_counter() - t0
    rows = []
    first = True
    for key, path in images.items():
        if first:
            t0 = time.perf_counter()
            warm = engine(path)
            warm_s = time.perf_counter() - t0
            first = False
        else:
            warm_s = None
            warm = None
        t0 = time.perf_counter()
        result = engine(path)
        engine_s = time.perf_counter() - t0
        txts, scores = signature(result)
        elapse = getattr(result, "elapse_list", None)
        rows.append(
            {
                "pdf": key[0],
                "page_number": key[1],
                "warmup_s": warm_s,
                "engine_s": engine_s,
                "elapse_det_cls_rec_s": [float(item) for item in elapse] if elapse else None,
                "text_count": len(txts),
                "txts": txts,
                "scores": scores,
            }
        )
        print(
            f"  {key[0]} p{key[1]} warm {warm_s} engine {engine_s:.3f} "
            f"elapse {rows[-1]['elapse_det_cls_rec_s']} texts {len(txts)}",
            flush=True,
        )
        if warm is not None:
            warm_txts, warm_scores = signature(warm)
            rows[-1]["warmup_text_match"] = warm_txts == txts and warm_scores == scores
    # Classification-off is measured once, on the default engine.
    cls_rows = []
    if label == "default":
        for key, path in images.items():
            engine(path, use_cls=False)
            t0 = time.perf_counter()
            result = engine(path, use_cls=False)
            engine_s = time.perf_counter() - t0
            txts, scores = signature(result)
            cls_rows.append(
                {
                    "pdf": key[0],
                    "page_number": key[1],
                    "engine_s": engine_s,
                    "text_count": len(txts),
                    "txts": txts,
                    "scores": scores,
                }
            )
            print(
                f"  no_cls {key[0]} p{key[1]} engine {engine_s:.3f} texts {len(txts)}",
                flush=True,
            )
    del engine
    gc.collect()
    return {"label": label, "init_s": init_s, "pages": rows, "no_cls": cls_rows}


def compare(baseline_rows, rows):
    report = []
    for base, other in zip(baseline_rows, rows):
        text_match = base["txts"] == other["txts"]
        score_match = base["scores"] == other["scores"]
        max_score_delta = None
        flipped_low_confidence = None
        if len(base["scores"]) == len(other["scores"]):
            deltas = [abs(a - b) for a, b in zip(base["scores"], other["scores"])]
            max_score_delta = max(deltas) if deltas else 0.0
            flipped_low_confidence = sum(
                (a < 0.80) != (b < 0.80) for a, b in zip(base["scores"], other["scores"])
            )
        report.append(
            {
                "pdf": other["pdf"],
                "page_number": other["page_number"],
                "engine_s": other["engine_s"],
                "baseline_engine_s": base["engine_s"],
                "text_match": text_match,
                "score_match": score_match,
                "max_score_delta": max_score_delta,
                "flipped_low_confidence": flipped_low_confidence,
                "text_count": other["text_count"],
                "baseline_text_count": base["text_count"],
            }
        )
    return report


def main():
    with tempfile.TemporaryDirectory() as directory:
        images = render_targets(directory)
        results = [run_config(label, params, images) for label, params in CONFIGS]
    baseline = results[0]
    summary = []
    for item in results:
        summary.append(
            {
                "label": item["label"],
                "init_s": item["init_s"],
                "pages": compare(baseline["pages"], item["pages"]),
                "no_cls": compare(baseline["pages"], item["no_cls"]) if item["no_cls"] else None,
            }
        )
    payload = {"summary": summary}
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
