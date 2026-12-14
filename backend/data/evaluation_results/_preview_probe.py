"""Compare first-page PDF.js paint strategies. Writes a JSON result and does not touch production files."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))
sys.path.insert(0, str(BACKEND_ROOT / "tests"))

import test_performance as perf

OUT = BACKEND_ROOT / "data" / "evaluation_results" / "milestone4_preview_probe.json"
PDFJS = REPO_ROOT / "frontend" / "public"

PROBE_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>probe</title>
<style>html,body{margin:0;height:100%;background:#fff}#scroller{height:100vh;overflow:auto}</style>
</head><body><div id="scroller"></div>
<script type="module">
const load = new Function("url", "return import(url)");
const pdfjs = await load("/pdf.min.mjs");
pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
const scroller = document.getElementById("scroller");
const frameWidth = Math.max(240, scroller.clientWidth - 48);

function fingerprint(canvas) {
  const ctx = canvas.getContext("2d");
  const stepX = Math.max(1, Math.floor(canvas.width / 24));
  const stepY = Math.max(1, Math.floor(canvas.height / 24));
  let sum = 0;
  let n = 0;
  const points = [];
  for (let y = 0; y < canvas.height; y += stepY) {
    for (let x = 0; x < canvas.width; x += stepX) {
      const px = ctx.getImageData(x, y, 1, 1).data;
      const lum = px[0] + px[1] + px[2];
      sum += lum;
      n += 1;
      if (points.length < 12) points.push([x, y, px[0], px[1], px[2], px[3]]);
    }
  }
  return { samples: n, mean: n ? sum / n : 0, points };
}

async function once(mode) {
  const params = { url: "/doc.pdf", enableHWA: mode === "hwa" };
  const task = pdfjs.getDocument(params);
  const tDoc = performance.now();
  const pdf = await task.promise;
  const docMs = performance.now() - tDoc;
  const tPage = performance.now();
  const pdfPage = await pdf.getPage(1);
  const pageMs = performance.now() - tPage;
  const base = pdfPage.getViewport({ scale: 1 });
  const viewport = pdfPage.getViewport({ scale: frameWidth / base.width });
  const canvas = document.createElement("canvas");
  canvas.width = Math.ceil(viewport.width);
  canvas.height = Math.ceil(viewport.height);
  const renderParams = { canvas, viewport };
  if (mode === "current") {
    renderParams.canvasContext = canvas.getContext("2d");
  }
  if (mode === "print") {
    renderParams.canvasContext = canvas.getContext("2d");
    renderParams.intent = "print";
  }
  if (mode === "no_annot") {
    renderParams.annotationMode = 0;
  }
  const tRender = performance.now();
  await pdfPage.render(renderParams).promise;
  const renderMs = performance.now() - tRender;
  const print = fingerprint(canvas);
  await pdf.destroy();
  return {
    mode,
    docMs, pageMs, renderMs,
    width: canvas.width,
    height: canvas.height,
    mean: print.mean,
    samples: print.samples,
    points: print.points,
  };
}

const modes = ["current", "canvas_only", "hwa", "print", "no_annot"];
const runs = [];
for (const mode of modes) {
  runs.push(await once(mode));
  runs.push(await once(mode));
}
window.__probe = { done: true, frameWidth, runs };
</script></body></html>
"""


def probe_document(browser, document):
    root = Path(tempfile.mkdtemp(prefix="gist-preview-probe-"))
    perf.assert_isolated(root)
    try:
        (root / "pdf.min.mjs").symlink_to(PDFJS / "pdf.min.mjs")
        (root / "pdf.worker.min.mjs").symlink_to(PDFJS / "pdf.worker.min.mjs")
        (root / "doc.pdf").symlink_to(document["path"])
        (root / "index.html").write_text(PROBE_HTML, encoding="utf-8")
        server = perf._QuietHandler.serve(root)
        try:
            context = browser.new_context(viewport={"width": 1100, "height": 800})
            page = context.new_page()
            page.goto(server.url, wait_until="domcontentloaded")
            page.wait_for_function("() => window.__probe && window.__probe.done", timeout=180000)
            metrics = page.evaluate("() => window.__probe")
            context.close()
        finally:
            server.shutdown()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return metrics


def main():
    documents = perf.discover_documents()
    print("Official harness before any viewer change", flush=True)
    before = perf.measure_preview(documents, 3)
    from playwright.sync_api import sync_playwright

    probes = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for document in documents:
                if document["role"] == "unavailable":
                    continue
                print(f"probe {document['name']}", flush=True)
                probes.append({
                    "name": document["name"],
                    "result": probe_document(browser, document),
                })
        finally:
            browser.close()
    payload = {"before": before, "probes": probes}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {OUT}", flush=True)
    for item in probes:
        print(item["name"], "frame", item["result"].get("frameWidth"))
        for run in item["result"]["runs"]:
            print(
                f"  {run['mode']} render {run['renderMs']:.1f} doc {run['docMs']:.1f} "
                f"page {run['pageMs']:.1f} mean {run['mean']:.1f} {run['width']}x{run['height']}"
            )


if __name__ == "__main__":
    main()
