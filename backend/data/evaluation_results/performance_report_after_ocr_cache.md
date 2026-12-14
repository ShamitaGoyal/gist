# Gist performance baseline

Generated: 2026-11-19T01:24:39.204264+00:00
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
- Ollama models loaded before the suite: nomic-embed-text:latest, llama3.2:1b

## Documents

| Role | File | Pages | Size |
| --- | --- | ---: | ---: |
| small | sample.pdf | 8 | 5.84 MB |
| medium | meridian.pdf | 14 | 9.25 MB |
| large | unavailable |  | No PDF with about 50 pages is in backend/data/pdf_files. The longest sample is meridian.pdf at 14 pages. |

## B. Upload performance

The upload response includes ingestion. `success` is the registry status when the response returns.

| File | MB | Save | Ingestion began | Registry success | HTTP response | Runs |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| sample.pdf | 5.84 | 0.018s | 0.032s | 31.677s | 31.682s | 51.645, 21.708, 21.694 |
| meridian.pdf | 9.25 | 0.012s | 0.037s | 64.808s | 64.813s | 108.810, 43.142, 42.489 |

## C. Ingestion performance

Shares use average stage time divided by average total ingestion time. Figure detection and the standalone file read are outside that total.
BM25 preparation is absent because ingestion does not build a BM25 index.

### sample.pdf

Model state before each successful run: run 1 warm, run 2 warm, run 3 warm. A run is cold when nomic-embed-text or llama3.2 was not already loaded in Ollama.

| Stage | Average | Min | Max | Share | Runs |
| --- | ---: | ---: | ---: | ---: | --- |
| PDF extraction | 6.706s | 6.613s | 6.776s | 21.2% | 6.613, 6.731, 6.776 |
| Semantic chunking | 12.044s | 11.997s | 12.133s | 38.1% | 12.133, 12.003, 11.997 |
| Chunking embeddings (included above) | 11.929s | 11.893s | 11.996s | included | 11.996, 11.898, 11.893 |
| Figure OCR | 9.905s | 0.010s | 29.683s | 31.3% | 29.683, 0.022, 0.010 |
| Embedding generation | 2.876s | 2.779s | 3.060s | 9.1% | 3.060, 2.789, 2.779 |
| Vector storage | 0.112s | 0.083s | 0.126s | 0.4% | 0.126, 0.126, 0.083 |
| Registry write | 0.001s | 0.001s | 0.002s | 0.0% | 0.002, 0.001, 0.001 |
| Unaccounted inside ingestion | 0.000s | 0.000s | 0.001s | 0.0% | 0.001, 0.000, 0.000 |
| Total ingestion | 31.645s | 21.646s | 51.617s | 100.0% | 51.617, 21.673, 21.646 |

Final embedding throughput: average 15.33 texts/second (runs 14.379, 15.774, 15.833).
Separate figure-detection pass: average 0.036s. This repeats the `_worth_ocr` check and is not added to the OCR row.
Separate file read: average 0.095s. Extraction opens the PDF again.

### meridian.pdf

Model state before each successful run: run 1 warm, run 2 warm, run 3 warm. A run is cold when nomic-embed-text or llama3.2 was not already loaded in Ollama.

| Stage | Average | Min | Max | Share | Runs |
| --- | ---: | ---: | ---: | ---: | --- |
| PDF extraction | 20.563s | 19.872s | 21.676s | 31.7% | 21.676, 20.142, 19.872 |
| Semantic chunking | 17.227s | 16.980s | 17.428s | 26.6% | 17.428, 17.273, 16.980 |
| Chunking embeddings (included above) | 17.081s | 16.851s | 17.263s | included | 17.263, 17.130, 16.851 |
| Figure OCR | 21.243s | 0.024s | 63.664s | 32.8% | 63.664, 0.041, 0.024 |
| Embedding generation | 5.618s | 5.487s | 5.861s | 8.7% | 5.861, 5.487, 5.505 |
| Vector storage | 0.118s | 0.069s | 0.145s | 0.2% | 0.141, 0.145, 0.069 |
| Registry write | 0.001s | 0.001s | 0.002s | 0.0% | 0.001, 0.002, 0.001 |
| Unaccounted inside ingestion | 0.000s | 0.000s | 0.000s | 0.0% | 0.000, 0.000, 0.000 |
| Total ingestion | 64.771s | 42.452s | 108.771s | 100.0% | 108.771, 43.090, 42.452 |

Final embedding throughput: average 10.87 texts/second (runs 10.408, 11.117, 11.080).
Separate figure-detection pass: average 0.410s. This repeats the `_worth_ocr` check and is not added to the OCR row.
Separate file read: average 0.200s. Extraction opens the PDF again.

## D. PDF preview performance

Times are milliseconds from navigation start, using the Performance API inside the harness. The viewer paints page 1 and page 2 only.

| File | Download | First byte | PDF.js document | First page visible | Second page | Usable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sample.pdf | 47 ms | 104 ms | 161 ms | 208 ms | 270 ms | 208 ms |
| meridian.pdf | 132 ms | 103 ms | 249 ms | 1219 ms | 2767 ms | 1219 ms |

All pages rendered: no. The implementation stops after the current page and one neighbor.
Download is the transfer duration. The other preview columns are milliseconds after navigation starts.
sample.pdf usable runs: 398.400, 112.600, 113.700 ms. Page 2 render runs: 453.100, 178.500, 179.100 ms.
sample.pdf: page 2 is painted below page 1, outside the 800px window, so the first screen shows page 1.
meridian.pdf usable runs: 1428.000, 1199.400, 1029.200 ms. Page 2 render runs: 2947.700, 2688.000, 2665.100 ms.
meridian.pdf: page 2 is painted below page 1, outside the 800px window, so the first screen shows page 1.

## E. RAG question-answering performance

The Ollama rows call llama3.2:1b. The mock row replaces only `generate_answer`. Query embedding is included in semantic retrieval. BM25 preparation is included in hybrid setup and is not part of ingestion.

| File | Chunks | Context chars | Query embed | Semantic | BM25 prepare | BM25 search | Context prep | Ollama | Total | Mock total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sample.pdf | 3 | 5873 | 0.031s | 0.033s | 0.003s | 0.000s | 0.001s | 2.989s | 3.078s | 0.074s |
| meridian.pdf | 3 | 5384 | 0.029s | 0.031s | 0.007s | 0.000s | 0.001s | 3.098s | 3.187s | 0.104s |
sample.pdf: the figure question added one OCR-chunk search and finished retrieval in 0.368s average (runs 0.138, 0.160, 0.806). That path did not call the answer model.
meridian.pdf: the figure question added one OCR-chunk search and finished retrieval in 0.166s average (runs 0.158, 0.164, 0.174). That path did not call the answer model.

## F. Bottleneck analysis

- sample.pdf: the slowest ingestion stage is Semantic chunking at 12.04s (38.1% of ingestion).
- sample.pdf: final embedding generation is 9.1% of ingestion. Embeddings inside semantic chunking are another 37.7%.
- sample.pdf: figure OCR is 31.3% of ingestion.
- sample.pdf: Ollama generation is 97.1% of question time (3.08s total, mock path 0.07s).
- meridian.pdf: the slowest ingestion stage is Figure OCR at 21.24s (32.8% of ingestion).
- meridian.pdf: final embedding generation is 8.7% of ingestion. Embeddings inside semantic chunking are another 26.4%.
- meridian.pdf: figure OCR is 32.8% of ingestion.
- meridian.pdf: Ollama generation is 97.2% of question time (3.19s total, mock path 0.10s).
- sample.pdf preview becomes usable at 208 ms. PDF transfer is 47 ms and first-page painting after the document loads is 48 ms.
- sample.pdf: all pages are not rendered.
- meridian.pdf preview becomes usable at 1219 ms. PDF transfer is 132 ms and first-page painting after the document loads is 970 ms.
- meridian.pdf: all pages are not rendered.

## G. Optimization recommendations

1. Reduce figure ocr before other ingestion work. On meridian.pdf, Figure OCR averaged 21.24s, 32.8% of ingestion.
2. Batch or cache the embedding calls made while semantic chunking chooses breakpoints. Semantic chunking spends a large share of ingestion inside nomic-embed-text, separate from the final embed_documents pass.
3. Skip OCR on pages that do not add novel figure text, and run the remaining pages outside the upload response. Figure OCR is at least 10% of ingestion on a measured PDF.
4. Return the upload response after the PDF is saved, and finish ingestion in a background task. The measured upload response includes the full ingestion. Background ingestion would shorten the HTTP response. It would not reduce the ingestion work itself.
5. Treat answer-model latency separately from retrieval. A faster local model, or streaming, would move question latency more than another retrieval change. Ollama generation is at least half of measured question time. The mock model isolates this from retrieval.
6. Spend preview work on painting the first page, not on the file transfer. On meridian.pdf, painting the first page after PDF.js parsed it took 970 ms. The PDF transfer was 132 ms.
7. Keep rendering only the visible page and its neighbor. The current viewer already leaves later pages as empty slots. Measuring all-page rendering would describe a pipeline this UI does not run.

## Method notes

- Stage timings are taken from one production upload request per run. The test patches the functions IngestionService already calls and restores them afterward.
- Total ingestion is the wall clock from the start of PDF extraction to the return of registry.record_success. It does not include multipart reading or the file write.
- The upload endpoint writes the PDF and then calls ingest_document before it responds. The registry status on success is 'success'. There is no 'ready' status.
- PDF extraction opens the file inside pymupdf4llm. A separate Path.read_bytes timing is reported and is not added to extraction.
- Semantic chunking calls nomic-embed-text while it chooses breakpoints. Those calls are included in semantic chunking and are also reported separately. They are not the later embed_documents pass.
- Figure detection is a separate call to the same _worth_ocr check. supplement_figures performs that check again, so detection is not added to the OCR share of ingestion.
- BM25 is not built during ingestion. HybridSearchService builds it when a question is asked.
- The preview harness follows PdfViewer.tsx: it imports /pdf.min.mjs, loads the PDF with getDocument, and renders only the current page and the next page. Later pages remain empty slots.
- Question answering uses Ollama llama3.2:1b. A mock model replaces only generate_answer. Gemini is not constructed.
- Temporary Chroma and registry directories are used. The production collection is not opened.
