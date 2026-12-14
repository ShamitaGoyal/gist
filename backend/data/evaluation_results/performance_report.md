# Gist performance baseline

Generated: 2026-11-19T02:41:41.497663+00:00
Status: complete

These numbers come from the runs recorded in this report. Stages that did not execute are omitted.

## A. Environment

- Operating system: macOS-27.2.1-arm64-arm-64bit
- Python: 3.12.1
- CPU: Apple M1
- Memory: 8.0 GB
- Answer model: llama3.2:1b (Ollama, not Gemini)
- Embedding model: nomic-embed-text
- PDF viewer: pdfjs-dist 5.4.296 via /pdf.min.mjs, same loader as PdfViewer.tsx
- Browser: Chromium 159.0.8154.6, headless, viewport 1100×800
- Ollama models loaded before the suite: nomic-embed-text:latest

## Documents

| Role | File | Pages | Size |
| --- | --- | ---: | ---: |
| small | sample.pdf | 8 | 5.84 MB |
| medium | meridian.pdf | 14 | 9.25 MB |
| large | unavailable |  | No PDF with about 50 pages is in backend/data/pdf_files. The longest sample is meridian.pdf at 14 pages. |

## B. Upload performance

The upload response returns after the PDF is saved. Its registry status is processing. Registry success is the time from the request start until ingestion finishes. The UI label Ready corresponds to registry status success.

| File | MB | Save | Ingestion began | Registry success | HTTP response | Runs |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| sample.pdf | 5.84 | 0.023s | 0.045s | 31.672s | 0.089s | 0.055, 0.086, 0.125 |
| meridian.pdf | 9.25 | 0.025s | 0.057s | 66.344s | 0.082s | 0.119, 0.067, 0.061 |

## C. Ingestion performance

Shares use average stage time divided by average total ingestion time. Figure detection and the standalone file read are outside that total.
The Figure OCR average mixes one cache miss with later cache hits. First-time and cached times are listed under each file.
BM25 preparation is absent because ingestion does not build a BM25 index.

### sample.pdf

Model state before each successful run: run 1 cold, run 2 warm, run 3 warm. A run is cold when nomic-embed-text or llama3.2 was not already loaded in Ollama.

Failed attempts are excluded from the averages: attempt 1: RuntimeError: Ingestion failed: Semantic chunking failed for f50a22907a0844e481344ae055b362a1: Post "http://127.0.0.1:63191/tokenize": EOF (status code: 400)

| Stage | Average | Min | Max | Share | Runs |
| --- | ---: | ---: | ---: | ---: | --- |
| PDF extraction | 6.719s | 5.655s | 8.379s | 21.2% | 5.655, 6.122, 8.379 |
| Semantic chunking | 12.592s | 12.105s | 13.111s | 39.8% | 12.105, 12.559, 13.111 |
| Chunking embeddings (included above) | 12.471s | 11.996s | 12.966s | included | 11.996, 12.450, 12.966 |
| Figure OCR | 9.171s | 0.039s | 27.417s | 29.0% | 27.417, 0.039, 0.057 |
| Embedding generation | 3.014s | 2.921s | 3.089s | 9.5% | 2.921, 3.031, 3.089 |
| Vector storage | 0.129s | 0.119s | 0.148s | 0.4% | 0.119, 0.148, 0.120 |
| Registry write | 0.002s | 0.001s | 0.003s | 0.0% | 0.001, 0.003, 0.002 |
| Unaccounted inside ingestion | 0.000s | 0.000s | 0.001s | 0.0% | 0.000, 0.000, 0.001 |
| Total ingestion | 31.627s | 21.902s | 48.218s | 100.0% | 48.218, 21.902, 24.760 |

Final embedding throughput: average 14.61 texts/second (runs 15.064, 14.516, 14.243).
Separate figure-detection pass: average 0.080s. This repeats the `_worth_ocr` check and is not added to the OCR row.
Separate file read: average 0.107s. Extraction opens the PDF again.
First-time figure OCR: average 27.417s (runs 27.417). Cached figure OCR: average 0.048s (runs 0.039, 0.057).
First-time ingestion: average 48.218s (runs 48.218). Repeat ingestion: average 23.331s (runs 21.902, 24.760).
Time until ready, first trial: average 48.241s (runs 48.241). Repeat trials: average 23.387s (runs 21.940, 24.833).
OCR chunks per run: [5, 5, 5]. OCR pages per run: [[2, 3, 4, 5, 6], [2, 3, 4, 5, 6], [2, 3, 4, 5, 6]]. Page 4 OCR text contains 'prefix': [False, False, False].

### meridian.pdf

Model state before each successful run: run 1 warm, run 2 warm, run 3 warm. A run is cold when nomic-embed-text or llama3.2 was not already loaded in Ollama.

| Stage | Average | Min | Max | Share | Runs |
| --- | ---: | ---: | ---: | ---: | --- |
| PDF extraction | 20.141s | 20.079s | 20.178s | 30.4% | 20.164, 20.079, 20.178 |
| Semantic chunking | 17.936s | 17.875s | 18.046s | 27.1% | 17.888, 17.875, 18.046 |
| Chunking embeddings (included above) | 17.787s | 17.723s | 17.894s | included | 17.745, 17.723, 17.894 |
| Figure OCR | 22.210s | 0.037s | 66.533s | 33.5% | 66.533, 0.037, 0.059 |
| Embedding generation | 5.849s | 5.687s | 6.080s | 8.8% | 6.080, 5.780, 5.687 |
| Vector storage | 0.148s | 0.143s | 0.156s | 0.2% | 0.143, 0.146, 0.156 |
| Registry write | 0.002s | 0.002s | 0.003s | 0.0% | 0.003, 0.002, 0.002 |
| Unaccounted inside ingestion | 0.000s | 0.000s | 0.001s | 0.0% | 0.001, 0.000, 0.000 |
| Total ingestion | 66.287s | 43.920s | 110.811s | 100.0% | 110.811, 43.920, 44.129 |

Final embedding throughput: average 10.44 texts/second (runs 10.032, 10.554, 10.725).
Separate figure-detection pass: average 0.426s. This repeats the `_worth_ocr` check and is not added to the OCR row.
Separate file read: average 0.205s. Extraction opens the PDF again.
First-time figure OCR: average 66.533s (runs 66.533). Cached figure OCR: average 0.048s (runs 0.037, 0.059).
First-time ingestion: average 110.811s (runs 110.811). Repeat ingestion: average 44.024s (runs 43.920, 44.129).
Time until ready, first trial: average 110.906s (runs 110.906). Repeat trials: average 44.063s (runs 43.968, 44.158).
OCR chunks per run: [9, 9, 9]. OCR pages per run: [[1, 2, 4, 5, 6, 7, 8, 9, 10], [1, 2, 4, 5, 6, 7, 8, 9, 10], [1, 2, 4, 5, 6, 7, 8, 9, 10]]. Page 4 OCR text contains 'prefix': [True, True, True].

## D. PDF preview performance

Times are milliseconds from navigation start, using the Performance API inside the harness. The viewer paints page 1 and page 2 only.

| File | Download | First byte | PDF.js document | First page visible | Second page | Usable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sample.pdf | 43 ms | 94 ms | 146 ms | 193 ms | 252 ms | 193 ms |
| meridian.pdf | 67 ms | 66 ms | 147 ms | 1078 ms | 2563 ms | 1078 ms |

All pages rendered: no. The implementation stops after the current page and one neighbor.
Download is the transfer duration. The other preview columns are milliseconds after navigation starts.
sample.pdf usable runs: 371.100, 95.000, 113.100 ms. Page 2 render runs: 433.900, 143.500, 177.300 ms.
sample.pdf: page 2 is painted below page 1, outside the 800px window, so the first screen shows page 1.
meridian.pdf usable runs: 1184.500, 986.600, 1063.100 ms. Page 2 render runs: 2664.300, 2474.000, 2551.700 ms.
meridian.pdf: page 2 is painted below page 1, outside the 800px window, so the first screen shows page 1.

## E. RAG question-answering performance

The Ollama rows call llama3.2:1b. The mock row replaces only `generate_answer`. Query embedding is included in semantic retrieval. BM25 preparation is included in hybrid setup and is not part of ingestion.

| File | Chunks | Context chars | Query embed | Semantic | BM25 prepare | BM25 search | Context prep | Ollama | Total | Mock total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sample.pdf | 3 | 5873 | 0.042s | 0.045s | 0.004s | 0.001s | 0.004s | 3.996s | 4.109s | 0.072s |
| meridian.pdf | 3 | 5384 | 0.032s | 0.034s | 0.007s | 0.000s | 0.001s | 3.147s | 3.245s | 0.130s |
sample.pdf: the figure question added one OCR-chunk search and finished retrieval in 1.108s average (runs 2.049, 1.141, 0.133). That path did not call the answer model.
meridian.pdf: the figure question added one OCR-chunk search and finished retrieval in 0.179s average (runs 0.150, 0.155, 0.231). That path did not call the answer model.

## F. Bottleneck analysis

- sample.pdf: the slowest ingestion stage is Semantic chunking at 12.59s (39.8% of ingestion).
- sample.pdf: final embedding generation is 9.5% of ingestion. Embeddings inside semantic chunking are another 39.4%.
- sample.pdf: figure OCR is 29.0% of ingestion.
- sample.pdf: Ollama generation is 97.2% of question time (4.11s total, mock path 0.07s).
- meridian.pdf: the slowest ingestion stage is Figure OCR at 22.21s (33.5% of ingestion).
- meridian.pdf: final embedding generation is 8.8% of ingestion. Embeddings inside semantic chunking are another 26.8%.
- meridian.pdf: figure OCR is 33.5% of ingestion.
- meridian.pdf: Ollama generation is 97.0% of question time (3.25s total, mock path 0.13s).
- sample.pdf preview becomes usable at 193 ms. PDF transfer is 43 ms and first-page painting after the document loads is 47 ms.
- sample.pdf: all pages are not rendered.
- meridian.pdf preview becomes usable at 1078 ms. PDF transfer is 67 ms and first-page painting after the document loads is 931 ms.
- meridian.pdf: all pages are not rendered.

## G. Optimization recommendations

1. Reduce figure ocr before other ingestion work. On meridian.pdf, Figure OCR averaged 22.21s, 33.5% of ingestion.
2. Batch or cache the embedding calls made while semantic chunking chooses breakpoints. Semantic chunking spends a large share of ingestion inside nomic-embed-text, separate from the final embed_documents pass.
3. Keep the current OCR pages. First-time recognition is still the cache-miss cost, and cached OCR is already short. Figure OCR is at least 10% of mixed-run ingestion on a measured PDF. Page skipping was measured earlier and changed the recognized text, so it is not recommended.
4. Treat answer-model latency separately from retrieval. A faster local model, or streaming, would move question latency more than another retrieval change. Ollama generation is at least half of measured question time. The mock model isolates this from retrieval.
5. Spend preview work on painting the first page, not on the file transfer. On meridian.pdf, painting the first page after PDF.js parsed it took 931 ms. The PDF transfer was 67 ms.
6. Keep rendering only the visible page and its neighbor. The current viewer already leaves later pages as empty slots. Measuring all-page rendering would describe a pipeline this UI does not run.

## H. Comparison with the original baseline

Original baseline generated 2026-11-19T00:56:31Z on Apple M1, 8 GB, macOS 27.2.1 arm64, Python 3.12.1, Chromium 159.0.8154.6.
That upload call blocked until ingestion finished, figure OCR was not cached, and sample run 1 was cold because Ollama had no models loaded.
There is no PDF of about 50 pages. The large-document row is not_measured.
A negative change is a shorter time.

### sample.pdf

First-time ingestion: 48.218s vs baseline 58.612s, -10.394s (-17.7%)
Repeat ingestion: 23.331s vs baseline 58.612s, -35.281s (-60.2%)
Upload HTTP response: 0.089s vs baseline 58.686s, -58.597s (-99.8%). The baseline response included ingestion. This response returns after the file is saved.
Time until ready, first trial: 48.241s vs baseline 58.686s, -10.445s (-17.8%)
Time until ready, repeat trials: 23.387s vs baseline 58.686s, -35.299s (-60.1%)
First-time figure OCR: 27.417s vs baseline 34.716s, -7.299s (-21.0%)
Cached figure OCR: 0.048s vs baseline 34.716s, -34.668s (-99.9%)
Semantic chunking: 12.592s vs baseline 13.257s, -0.665s (-5.0%)
First-page usable preview: 193 ms vs baseline 186 ms, +7 ms (+3.8%)
Retrieval observables for 'What is the main claim of this paper?': chunks 3 vs baseline 3, context characters 5873 vs baseline 5873. Graded relevance on the 17-question set was not re-scored in this suite.
OCR chunks this run: [5, 5, 5] vs baseline 5. OCR pages: [[2, 3, 4, 5, 6], [2, 3, 4, 5, 6], [2, 3, 4, 5, 6]].

### meridian.pdf

First-time ingestion: 110.811s vs baseline 133.395s, -22.584s (-16.9%)
Repeat ingestion: 44.024s vs baseline 133.395s, -89.371s (-67.0%)
Upload HTTP response: 0.082s vs baseline 134.634s, -134.552s (-99.9%). The baseline response included ingestion. This response returns after the file is saved.
Time until ready, first trial: 110.906s vs baseline 134.634s, -23.728s (-17.6%)
Time until ready, repeat trials: 44.063s vs baseline 134.634s, -90.571s (-67.3%)
First-time figure OCR: 66.533s vs baseline 72.574s, -6.041s (-8.3%)
Cached figure OCR: 0.048s vs baseline 72.574s, -72.526s (-99.9%)
Semantic chunking: 17.936s vs baseline 18.700s, -0.764s (-4.1%)
First-page usable preview: 1078 ms vs baseline 1192 ms, -114 ms (-9.6%)
Retrieval observables for 'What is the main claim of this paper?': chunks 3 vs baseline 3, context characters 5384 vs baseline 5384. Graded relevance on the 17-question set was not re-scored in this suite.
OCR chunks this run: [9, 9, 9] vs baseline 9. OCR pages: [[1, 2, 4, 5, 6, 7, 8, 9, 10], [1, 2, 4, 5, 6, 7, 8, 9, 10], [1, 2, 4, 5, 6, 7, 8, 9, 10]].
Page 4 OCR contains 'prefix': [True, True, True]. The baseline requirement is that this stays true.


## Method notes

- Stage timings are taken from one production upload request per run. The test patches the functions IngestionService already calls and restores them afterward.
- Total ingestion is the wall clock from the start of PDF extraction to the return of registry.record_success. It does not include multipart reading or the file write.
- The upload endpoint saves the PDF, records status processing, and returns. Ingestion runs on one in-process queue. The registry status on success is 'success', which the UI labels Ready.
- PDF extraction opens the file inside pymupdf4llm. A separate Path.read_bytes timing is reported and is not added to extraction.
- Semantic chunking calls nomic-embed-text while it chooses breakpoints. Those calls are included in semantic chunking and are also reported separately. They are not the later embed_documents pass.
- Figure detection is a separate call to the same _worth_ocr check. supplement_figures performs that check again, so detection is not added to the OCR share of ingestion.
- BM25 is not built during ingestion. HybridSearchService builds it when a question is asked.
- The preview harness follows PdfViewer.tsx: it imports /pdf.min.mjs, loads the PDF with getDocument, and renders only the current page and the next page. Later pages remain empty slots.
- Question answering uses Ollama llama3.2:1b. A mock model replaces only generate_answer. Gemini is not constructed.
- Temporary Chroma and registry directories are used. The production collection is not opened.
- The first successful trial of each PDF calls clear_ocr_cache() before upload, so its figure OCR is a cache miss. Later trials of that PDF reuse the in-memory cache. The Figure OCR average mixes those trials. First-time and cached OCR are also reported separately.
- HTTP response time is the upload request. Time until ready is registry_available_s, from the start of that request until registry status success. The original 2026-11-19T00:56:31Z baseline blocked the upload until ingestion finished, and it did not cache figure OCR.
- Section H repeats that original baseline and compares it with this run. A missing value is written as not_measured.

## I. Phase 1 answers

Hardware for this suite matches the original baseline machine: Apple M1, 8.0 GB, macOS 27.2.1 arm64, Python 3.12.1, Chromium 159.0.8154.6. Embedding model nomic-embed-text. Answer model llama3.2:1b. nomic-embed-text was already loaded. There is no PDF of about 50 pages.

Sample run 1 of the original baseline was cold because Ollama had no models loaded. In this suite, sample attempt 1 failed with an Ollama tokenize EOF during semantic chunking and is excluded. The recorded sample first trial is the retry, still a cache miss, and it is marked cold because llama3.2 was not loaded yet.

### How much faster first-time ingestion is

sample.pdf: 48.218s versus baseline 58.612s, −10.394s (−17.7%). meridian.pdf: 110.811s versus 133.395s, −22.584s (−16.9%). No OCR or chunking code change accounts for that gap. This suite's first figure-OCR passes were 27.417s and 66.533s, against baseline averages of 34.716s and 72.574s. Extraction on this run was also shorter for Meridian (about 20.1s versus 33.130s). Those are measurement differences on the same pipeline.

### How much faster repeat ingestion is

sample.pdf: 23.331s versus baseline 58.612s, −35.281s (−60.2%). meridian.pdf: 44.024s versus 133.395s, −89.371s (−67.0%). The repeat trials reuse the in-memory figure-OCR cache. Cached OCR was 0.048s on both PDFs. The baseline had no OCR cache, so every baseline run paid full recognition.

### How quickly the upload endpoint responds

The response returns after the file is saved, with registry status processing. sample.pdf HTTP average 0.089s (0.055, 0.086, 0.125). meridian.pdf HTTP average 0.082s (0.119, 0.067, 0.061). The baseline HTTP averages, 58.686s and 134.634s, included the full ingestion. A held-ingest API test returned in 0.0139s while status stayed processing.

### How long until a document is ready

Ready means registry status success. sample.pdf first trial 48.241s, repeat trials 23.387s. meridian.pdf first trial 110.906s, repeat trials 44.063s. Compared with the baseline HTTP time, which was the time until ready: sample first −10.445s (−17.8%) and repeat −35.299s (−60.1%); meridian first −23.728s (−17.6%) and repeat −90.571s (−67.3%).

### How much faster the first PDF page renders

sample.pdf usable average 193 ms versus baseline 186 ms (+7 ms, +3.8%). Runs: 371.1, 95.0, 113.1 ms. meridian.pdf usable average 1078 ms versus 1192 ms (−114 ms, −9.6%). Runs: 1184.5, 986.6, 1063.1 ms. Page 2 stays below the 800px fold. The viewer code was not changed. The Meridian movement sits inside the original run spread of 985.7–1342.8 ms.

### Whether semantic chunking got faster

The chunker was not changed. This suite averaged 12.592s for sample.pdf (baseline 13.257s, −0.665s, −5.0%) and 17.936s for meridian.pdf (baseline 18.700s, −0.764s, −4.1%). A separate per-page measurement recorded 12.445s and 17.735s, of which embedding was 12.357s and 17.647s. Non-embedding work was 0.088s on each PDF.

### Whether retrieval quality changed

For "What is the main claim of this paper?" both PDFs still returned 3 chunks and the same context sizes, 5873 and 5384 characters. OCR output stayed at 5 chunks on sample pages 2–6 and 9 chunks on meridian pages 1, 2, 4, 5, 6, 7, 8, 9, and 10. Meridian page 4 OCR text contains "prefix" on every trial. Graded relevance on the 17-question set was not re-scored: not_measured. Hybrid retrieval weights were left at BM25 + semantic RRF [0.5, 0.5], per-retriever k=3, RRF c=60.

### Whether any functionality regressed

The checks that ran still passed. Figure OCR, figure retrieval, and ingestion RAG tests passed earlier in this phase, with gist_documents at 216 before and after. Background-ingestion tests covered an early HTTP response, processing status, success, failure, duplicate submit, one job at a time, PDF access during processing, and a failed replacement that kept the previous index. The API and document-workflow tests passed. The OCR hybrid retrieval check kept 52 Meridian PDF chunks and gist_documents at 216. After this suite the production collection count was still 216. The library UI was checked against the running app: Processing, polling that stops, Ready, the stored error on failure, the PDF opening during processing, and chat staying disabled until success. test_vector_store.py was not executed because it writes the production collection.

### Milestone notes

1. First-time OCR. One RapidOCR engine, models warmed. Constructor 0.008s. First model load 1.040s. After that load, sample selected pages took render 0.260s, PNG 0.236s, engine 26.846s. Meridian selected pages took render 0.832s, PNG 0.381s, engine 53.366s. Fewer threads, a larger recognition batch, classification off, and zoom 1 or 1.5 were slower or changed the recognized text. Full supplement_figures after a cache clear: sample 27.119s then cached 0.006s, 5 chunks; meridian 54.957s then cached 0.011s, 9 chunks, page 4 prefix present. No production OCR change.

2. Background ingestion. Upload validates and saves, records processing, and queues the existing pipeline on one in-process thread. Success becomes success. Failure becomes failed. A failed replacement of an already successful document restores success and keeps the previous index. RAG answers only success documents. The PDF file endpoint stays available during processing.

3. Semantic chunking. sample.pdf: 8 embed calls, 606 texts, 598 unique, 39 chunks, average 1116 characters, max 5186. meridian.pdf: 14 embed calls, 677 texts, 677 unique, 52 chunks, average 1626 characters, max 6680. One embed_documents call of every combined sentence in sample.pdf failed twice with an Ollama tokenize EOF 400. No chunker change.

4. First-page paint. Official harness before any viewer edit: sample usable 204.9 ms, meridian usable 1282.4 ms. Render-mode probe (current context, canvas only, hardware acceleration, print intent, annotations off) kept the same pixel fingerprint. Meridian page-1 render times overlapped between 852 ms and 1253 ms, with no mode faster on both trials. Meridian page 1 paints three images stored at 4096 pixels into boxes about 75 points wide, and PDF.js stepwise-downscales them. No viewer change.

5. Full comparison. Three runs, temporary Chroma and registry. First successful trial of each PDF cleared the OCR cache. Results are sections B through H. The post-cache warm report that this file replaced is saved as performance_report_after_ocr_cache.md and performance_results_after_ocr_cache.json.

### Trade-offs and remaining bottlenecks

The upload returns in under a tenth of a second, and the document is still not queryable until success. One ingestion job runs at a time, so a second upload waits behind the first. Repeat ingestion is dominated by PDF extraction and semantic-chunking embeddings. First-time ingestion is dominated by RapidOCR recognition, about 27s on sample.pdf and 67s in this suite on meridian.pdf. Joining every page's sentences into one embedding request knocked Ollama over on this 8 GB machine. Meridian's first page still takes about a second to paint because PDF.js decodes those 4096-pixel images. Question time is almost entirely llama3.2:1b. A graded 17-question relevance run was not_measured.

### Files changed

Product and tests: backend/app/api/container.py, backend/app/api/routes/documents.py, backend/app/schemas/document.py, backend/app/services/document_registry.py, backend/app/services/ingestion_queue.py, backend/app/services/figure_ocr.py (in-memory OCR cache, kept; milestone 1 did not change the recognizer), backend/tests/test_api.py, backend/tests/test_background_ingestion.py, backend/tests/test_performance.py, frontend/components/chat/ChatPanel.tsx, frontend/components/documents/LibraryBoard.tsx, frontend/components/pdf/PdfReader.tsx, frontend/hooks/useWorkspace.tsx, frontend/lib/types.ts.

Measurement artifacts: backend/data/evaluation_results/performance_report.md, performance_results.json, the after-OCR-cache copies, milestone1_ocr_stages.json, milestone1_ocr_configs.json, milestone1_ocr_zoom.json, milestone1_ocr_cache_benchmark.json, milestone3_chunking.json, milestone4_preview_probe.json, and the _ocr_*, _chunk_bench.py, and _preview_probe.py scripts. frontend/scripts/preview-harness.html and preview-benchmark.mjs were already the preview harness. semantic_chunker.py and PdfViewer.tsx were not modified.
