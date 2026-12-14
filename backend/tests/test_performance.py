"""Opt-in performance baseline for upload, ingestion, preview, and question answering.

This file measures the existing pipeline. It does not change production behavior.
Regular test runs skip it.

From the backend directory:

    GIST_RUN_PERFORMANCE=1 ../.venv/bin/python tests/test_performance.py

Preview only, from the frontend directory:

    node scripts/preview-benchmark.mjs

The suite uses a temporary Chroma database and registry. It does not open the
production collection. Answer generation uses Ollama. Gemini is not called.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

import chromadb
import pymupdf
from fastapi.testclient import TestClient
from langchain_community.retrievers import BM25Retriever
from langchain_ollama import OllamaEmbeddings

from app.api.application import create_app
from app.api.container import build_container
from app.services import ingestion_service
from app.services.document_registry import DocumentRegistry
from app.services.figure_ocr import _worth_ocr, clear_ocr_cache
from app.services.figure_retrieval import retrieve_for_document
from app.services.grounding import build_grounded_prompt
from app.services.hybrid_search import HybridSearchService
from app.services.ingestion_service import IngestionService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore


REPORT_DIR = BACKEND_ROOT / "data" / "evaluation_results"
JSON_PATH = REPORT_DIR / "performance_results.json"
MARKDOWN_PATH = REPORT_DIR / "performance_report.md"
HARNESS_PATH = REPO_ROOT / "frontend" / "scripts" / "preview-harness.html"
PDFJS_DIR = REPO_ROOT / "frontend" / "public"
PRODUCTION_CHROMA = (BACKEND_ROOT / "data" / "chroma_db").resolve()
PRODUCTION_UPLOADS = (BACKEND_ROOT / "data" / "uploads").resolve()
PRODUCTION_REGISTRY = (BACKEND_ROOT / "data" / "document_registry.json").resolve()

NORMAL_QUESTION = "What is the main claim of this paper?"
FIGURE_QUESTION = "What does the figure diagram show?"
TARGET_PAGES = {"small": 5, "medium": 15, "large": 50}


class MockAnswerModel:
    """Replaces only answer generation. Retrieval still uses Ollama embeddings."""

    provider_name = "mock"

    def generate_answer(self, question, context):
        return "Mock answer for timing only."


def test_performance_suite():
    """Skipped unless GIST_RUN_PERFORMANCE=1, so the regular suite stays fast."""

    import pytest

    if os.environ.get("GIST_RUN_PERFORMANCE") != "1":
        pytest.skip(
            "Performance benchmarks are opt-in. "
            "Run: GIST_RUN_PERFORMANCE=1 python tests/test_performance.py"
        )
    run_suite()


def main():
    os.environ["GIST_RUN_PERFORMANCE"] = "1"
    try:
        run_suite()
    except Exception:
        traceback.print_exc()
        return 1
    return 0


def run_suite():
    runs = max(1, int(os.environ.get("GIST_PERFORMANCE_RUNS", "3")))
    preview_only = os.environ.get("GIST_PERFORMANCE_PREVIEW_ONLY") == "1"
    documents = discover_documents()
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "in_progress",
        "runs_requested": runs,
        "preview_only": preview_only,
        "environment": collect_environment(),
        "documents": [public_document(document) for document in documents],
        "methodology": methodology_notes(),
        "preview": None,
        "benchmarks": [],
        "analysis": None,
        "error": None,
    }
    write_reports(report)
    try:
        report["preview"] = measure_preview(documents, runs)
        write_reports(report)
        if not preview_only:
            for document in documents:
                if document["role"] == "unavailable":
                    continue
                print(f"\nBenchmarking {document['name']} ({document['pages']} pages)", flush=True)
                measure_document(document, runs, report)
                write_reports(report)
        report["status"] = (
            "complete"
            if report["benchmarks"] and all(item.get("complete", True) for item in report["benchmarks"])
            else "incomplete"
        )
        report["analysis"] = analyze(report)
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["analysis"] = analyze(report)
        write_reports(report)
        raise
    write_reports(report)
    print(f"\nWrote {JSON_PATH}")
    print(f"Wrote {MARKDOWN_PATH}")
    return report


def discover_documents():
    pdf_dir = BACKEND_ROOT / "data" / "pdf_files"
    found = []
    if pdf_dir.is_dir():
        for path in sorted(pdf_dir.glob("*.pdf")):
            document = pymupdf.open(path)
            try:
                found.append({
                    "path": path,
                    "name": path.name,
                    "pages": document.page_count,
                    "bytes": path.stat().st_size,
                })
            finally:
                document.close()
    if not found:
        raise RuntimeError(f"No sample PDFs found in {pdf_dir}")

    chosen = {}
    for role, target in TARGET_PAGES.items():
        best = min(found, key=lambda item: (abs(item["pages"] - target), item["bytes"]))
        if role == "large" and best["pages"] < 40:
            chosen[role] = {
                "role": "unavailable",
                "target_pages": target,
                "reason": (
                    "No PDF with about 50 pages is in backend/data/pdf_files. "
                    f"The longest sample is {best['name']} at {best['pages']} pages."
                ),
            }
            continue
        if any(item.get("path") == best["path"] for item in chosen.values()):
            continue
        chosen[role] = {**best, "role": role, "target_pages": target}
    return [item for item in chosen.values()]


def public_document(document):
    if document["role"] == "unavailable":
        return document
    return {
        "role": document["role"],
        "target_pages": document["target_pages"],
        "name": document["name"],
        "pages": document["pages"],
        "bytes": document["bytes"],
        "megabytes": document["bytes"] / (1024 * 1024),
        "path": str(document["path"].relative_to(REPO_ROOT)),
    }


def methodology_notes():
    return [
        "Stage timings are taken from one production upload request per run. The test patches the functions IngestionService already calls and restores them afterward.",
        "Total ingestion is the wall clock from the start of PDF extraction to the return of registry.record_success. It does not include multipart reading or the file write.",
        "The upload endpoint saves the PDF, records status processing, and returns. Ingestion runs on one in-process queue. The registry status on success is 'success', which the UI labels Ready.",
        "PDF extraction opens the file inside pymupdf4llm. A separate Path.read_bytes timing is reported and is not added to extraction.",
        "Semantic chunking calls nomic-embed-text while it chooses breakpoints. Those calls are included in semantic chunking and are also reported separately. They are not the later embed_documents pass.",
        "Figure detection is a separate call to the same _worth_ocr check. supplement_figures performs that check again, so detection is not added to the OCR share of ingestion.",
        "BM25 is not built during ingestion. HybridSearchService builds it when a question is asked.",
        "The preview harness follows PdfViewer.tsx: it imports /pdf.min.mjs, loads the PDF with getDocument, and renders only the current page and the next page. Later pages remain empty slots.",
        "Question answering uses Ollama llama3.2:1b. A mock model replaces only generate_answer. Gemini is not constructed.",
        "Temporary Chroma and registry directories are used. The production collection is not opened.",
        "The first successful trial of each PDF calls clear_ocr_cache() before upload, so its figure OCR is a cache miss. Later trials of that PDF reuse the in-memory cache. The Figure OCR average mixes those trials. First-time and cached OCR are also reported separately.",
        "HTTP response time is the upload request. Time until ready is registry_available_s, from the start of that request until registry status success. The original 2026-11-19T00:56:31Z baseline blocked the upload until ingestion finished, and it did not cache figure OCR.",
        "Section H repeats that original baseline and compares it with this run. A missing value is written as not_measured.",
    ]


def collect_environment():
    cpu = _sysctl("machdep.cpu.brand_string")
    memory = _sysctl("hw.memsize")
    ollama = ollama_ps()
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu": cpu,
        "memory_bytes": int(memory) if memory and memory.isdigit() else None,
        "ollama_model": "llama3.2:1b",
        "embedding_model": "nomic-embed-text",
        "ollama_at_start": ollama,
        "pdf_viewer": "pdfjs-dist 5.4.296 via /pdf.min.mjs, same loader as PdfViewer.tsx",
    }


def _sysctl(name):
    try:
        return subprocess.check_output(["sysctl", "-n", name], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def ollama_ps():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3) as response:
            payload = json.loads(response.read().decode())
    except Exception as exc:
        return {"reachable": False, "error": str(exc), "models": []}
    models = []
    for model in payload.get("models", []):
        models.append({
            "name": model.get("name"),
            "size": model.get("size"),
            "processor": (model.get("details") or {}).get("family"),
            "expires_at": model.get("expires_at"),
        })
    return {"reachable": True, "models": models}


def models_loaded(snapshot):
    names = " ".join(model.get("name") or "" for model in snapshot.get("models", []))
    return {
        "embedding_model_loaded": "nomic-embed-text" in names,
        "answer_model_loaded": "llama3.2" in names,
        "models": [model.get("name") for model in snapshot.get("models", [])],
    }


def measure_document(document, runs, report):
    print(f"  file read and figure detection use {document['path'].name}", flush=True)
    outcome = {
        "document": public_document(document),
        "runs": [],
        "failed_attempts": [],
        "complete": False,
    }
    report["benchmarks"].append(outcome)
    temp_root = Path(tempfile.mkdtemp(prefix="gist-perf-"))
    assert_isolated(temp_root)
    try:
        client = chromadb.PersistentClient(path=str(temp_root / "chroma"))
        store = VectorStore(client=client, collection_name="performance_benchmark")
        registry = DocumentRegistry(temp_root / "registry.json")
        upload_dir = temp_root / "uploads"
        llm = LLMService(provider="ollama")
        ingestion = IngestionService(vector_store=store, registry=registry, ocr_enabled=True)
        rag = RAGService(vector_store=store, registry=registry, llm_service=llm)
        container = build_container(
            registry=registry,
            vector_store=store,
            ingestion=ingestion,
            rag=rag,
            upload_dir=upload_dir,
            llm_service=llm,
        )
        app = create_app(container)
        with TestClient(app) as api:
            attempt = 0
            allowed = runs + 2
            while len(outcome["runs"]) < runs and attempt < allowed:
                attempt += 1
                print(f"  run {len(outcome['runs']) + 1}/{runs} (attempt {attempt})", flush=True)
                loaded = models_loaded(ollama_ps())
                try:
                    run = measure_run(
                        api,
                        container,
                        rag,
                        document,
                        len(outcome["runs"]),
                        loaded,
                        first_ocr=len(outcome["runs"]) == 0,
                    )
                except Exception as exc:
                    message = f"{type(exc).__name__}: {exc}"
                    outcome["failed_attempts"].append({"attempt": attempt, "error": message})
                    print(f"    attempt failed: {message}", flush=True)
                    if not _retryable(message) or attempt >= allowed:
                        break
                    time.sleep(8)
                    continue
                run["attempt"] = attempt
                outcome["runs"].append(run)
                outcome["summary"] = summarize_document(outcome["runs"])
                write_reports(report)
                print(
                    f"    upload {run['upload']['request_s']:.2f}s, "
                    f"ready {run['upload']['registry_available_s']:.2f}s, "
                    f"ingestion {run['ingestion']['total_s']:.2f}s, "
                    f"ocr {run['ingestion']['ocr_s']:.2f}s {run['ocr_timing']}, "
                    f"answer {run['question']['total_s']:.2f}s",
                    flush=True,
                )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
    outcome["complete"] = len(outcome["runs"]) == runs
    outcome["summary"] = summarize_document(outcome["runs"])
    if not outcome["runs"]:
        raise RuntimeError(
            f"No successful measurements for {document['name']}: "
            + "; ".join(item["error"] for item in outcome["failed_attempts"])
        )
    if not outcome["complete"]:
        print(
            f"    {len(outcome['runs'])} of {runs} runs succeeded. "
            "Averages use those runs only.",
            flush=True,
        )
    return outcome


def _retryable(message):
    folded = message.lower()
    return any(
        token in folded
        for token in ("ingestion failed", "connection reset", "eof", "status code: 400", "ollama")
    )


def measure_run(api, container, rag, document, index, loaded, first_ocr=False):
    if first_ocr:
        clear_ocr_cache()
    started_read = time.perf_counter()
    pdf_bytes = document["path"].read_bytes()
    file_read_s = time.perf_counter() - started_read
    detection_s, figure_pages = measure_figure_detection(document["path"])
    upload = measure_upload(api, container, document["path"].name, pdf_bytes)
    document_id = upload["document_id"]
    stored = container.vector_store.documents_for(document_id)
    ocr_chunks = [
        chunk for chunk in stored if chunk.metadata.get("source_type") == "ocr_figure"
    ]
    ocr_pages = sorted(
        int(chunk.metadata.get("page_number"))
        for chunk in ocr_chunks
        if chunk.metadata.get("page_number") is not None
    )
    page4_prefix = any(
        "prefix" in chunk.page_content
        and int(chunk.metadata.get("page_number") or 0) == 4
        for chunk in ocr_chunks
    )
    question = measure_question(rag, container, document_id, NORMAL_QUESTION, call_model=True)
    figure = measure_question(
        rag, container, document_id, FIGURE_QUESTION, call_model=False
    )
    mock = measure_question(
        rag,
        container,
        document_id,
        NORMAL_QUESTION,
        call_model=True,
        llm_service=MockAnswerModel(),
    )
    return {
        "run": index + 1,
        "cold_embedding": not loaded["embedding_model_loaded"],
        "cold_answer": not loaded["answer_model_loaded"],
        "models_loaded_before_run": loaded,
        "file_read_s": file_read_s,
        "figure_detection_s": detection_s,
        "figure_pages": figure_pages,
        "ocr_timing": "first_time" if first_ocr else "cached",
        "ocr_chunks": len(ocr_chunks),
        "ocr_pages": ocr_pages,
        "page4_ocr_contains_prefix": page4_prefix,
        "stored_chunks": len(stored),
        "upload": upload,
        "ingestion": upload["ingestion"],
        "question": question,
        "figure_retrieval": figure,
        "mock_question": mock,
    }


def measure_figure_detection(pdf_path):
    started = time.perf_counter()
    document = pymupdf.open(pdf_path)
    pages = []
    try:
        for page in document:
            if _worth_ocr(page):
                pages.append(page.number + 1)
    finally:
        document.close()
    return time.perf_counter() - started, pages


def measure_upload(api, container, filename, pdf_bytes):
    bucket = {}
    stage = {"name": None}
    embed_calls = []
    restore = []

    def wrap(module, name, stage_name, key):
        original = getattr(module, name)
        restore.append((module, name, original))

        def inner(*args, **kwargs):
            previous = stage["name"]
            stage["name"] = stage_name
            started = time.perf_counter()
            if key == "pdf_extraction_s":
                bucket["ingestion_began_at"] = started
            try:
                return original(*args, **kwargs)
            finally:
                bucket[key] = time.perf_counter() - started
                stage["name"] = previous

        setattr(module, name, inner)

    wrap(ingestion_service, "extract_pdf", "pdf_extraction", "pdf_extraction_s")
    wrap(ingestion_service, "chunk_pages", "semantic_chunking", "semantic_chunking_s")
    wrap(ingestion_service, "supplement_figures", "ocr", "ocr_s")

    real_embed = container.ingestion.embedding_service.embed_documents

    def timed_embed(texts):
        previous = stage["name"]
        stage["name"] = "embedding"
        started = time.perf_counter()
        try:
            vectors = real_embed(texts)
        finally:
            bucket["embedding_s"] = time.perf_counter() - started
            stage["name"] = previous
        bucket["embedding_texts"] = len(texts)
        bucket["embedding_vectors"] = len(vectors)
        return vectors

    container.ingestion.embedding_service.embed_documents = timed_embed
    real_replace = container.vector_store.replace_document

    def timed_replace(chunks, embeddings):
        started = time.perf_counter()
        try:
            return real_replace(chunks, embeddings)
        finally:
            bucket["vector_storage_s"] = time.perf_counter() - started

    container.vector_store.replace_document = timed_replace
    real_success = container.registry.record_success

    def timed_success(*args, **kwargs):
        started = time.perf_counter()
        try:
            return real_success(*args, **kwargs)
        finally:
            bucket["registry_s"] = time.perf_counter() - started
            bucket["registry_ready_at"] = time.perf_counter()

    container.registry.record_success = timed_success
    real_class_embed = OllamaEmbeddings.embed_documents

    def timed_class_embed(self, texts):
        started = time.perf_counter()
        try:
            return real_class_embed(self, texts)
        finally:
            embed_calls.append({
                "stage": stage["name"],
                "seconds": time.perf_counter() - started,
                "texts": len(texts),
            })

    OllamaEmbeddings.embed_documents = timed_class_embed
    real_write = Path.write_bytes

    def timed_write(self, data):
        started = time.perf_counter()
        try:
            return real_write(self, data)
        finally:
            try:
                if container.upload_dir.resolve() in Path(self).resolve().parents:
                    bucket["save_s"] = time.perf_counter() - started
            except OSError:
                pass

    Path.write_bytes = timed_write
    try:
        request_started = time.perf_counter()
        response = api.post(
            "/api/documents/upload",
            files={"file": (filename, pdf_bytes, "application/pdf")},
        )
        request_s = time.perf_counter() - request_started
        if response.status_code == 201:
            early = response.json()
            queue = getattr(container, "ingestion_queue", None)
            if queue is not None and early.get("ingestion_status") not in {"success", "failed"}:
                if not queue.wait(timeout=900):
                    raise RuntimeError("Timed out waiting for background ingestion")
    finally:
        for module, name, original in restore:
            setattr(module, name, original)
        container.ingestion.embedding_service.embed_documents = real_embed
        container.vector_store.replace_document = real_replace
        container.registry.record_success = real_success
        OllamaEmbeddings.embed_documents = real_class_embed
        Path.write_bytes = real_write

    if response.status_code != 201:
        raise RuntimeError(
            f"Upload failed with HTTP {response.status_code}: {response.text[:300]}"
        )
    body = response.json()
    record = container.registry.get_document(body["document_id"])
    if record is None or record.get("ingestion_status") != "success":
        detail = (record or {}).get("error") or "ingestion failed"
        raise RuntimeError(f"Ingestion failed: {detail}")
    required = ("ingestion_began_at", "registry_ready_at", "pdf_extraction_s", "semantic_chunking_s", "embedding_s", "vector_storage_s", "registry_s")
    missing = [key for key in required if key not in bucket]
    if missing:
        raise RuntimeError(f"Upload did not reach expected stages: {missing}")
    ingestion_total = bucket["registry_ready_at"] - bucket["ingestion_began_at"]
    chunker_embeds = [call for call in embed_calls if call["stage"] == "semantic_chunking"]
    final_embeds = [call for call in embed_calls if call["stage"] == "embedding"]
    stage_sum = sum(
        bucket[key]
        for key in (
            "pdf_extraction_s",
            "semantic_chunking_s",
            "ocr_s",
            "embedding_s",
            "vector_storage_s",
            "registry_s",
        )
        if key in bucket
    )
    ingestion = {
        "total_s": ingestion_total,
        "pdf_extraction_s": bucket["pdf_extraction_s"],
        "semantic_chunking_s": bucket["semantic_chunking_s"],
        "semantic_chunking_embedding_s": sum(call["seconds"] for call in chunker_embeds),
        "semantic_chunking_embedding_calls": len(chunker_embeds),
        "semantic_chunking_embedding_texts": sum(call["texts"] for call in chunker_embeds),
        "ocr_s": bucket.get("ocr_s", 0.0),
        "embedding_s": bucket["embedding_s"],
        "embedding_texts": bucket.get("embedding_texts", 0),
        "embedding_vectors": bucket.get("embedding_vectors", 0),
        "embedding_texts_per_second": (
            bucket["embedding_texts"] / bucket["embedding_s"]
            if bucket.get("embedding_s")
            else None
        ),
        "final_embed_call_s": sum(call["seconds"] for call in final_embeds),
        "vector_storage_s": bucket["vector_storage_s"],
        "registry_s": bucket["registry_s"],
        "accounted_s": stage_sum,
        "unaccounted_s": ingestion_total - stage_sum,
        "bm25_during_ingestion": False,
    }
    return {
        "status_code": response.status_code,
        "request_s": request_s,
        "save_s": bucket.get("save_s"),
        "file_bytes": len(pdf_bytes),
        "megabytes": len(pdf_bytes) / (1024 * 1024),
        "ingestion_began_s": bucket["ingestion_began_at"] - request_started,
        "registry_available_s": bucket["registry_ready_at"] - request_started,
        "response_includes_completed_ingestion": body.get("ingestion_status") == "success",
        "ingestion_status": body.get("ingestion_status"),
        "final_ingestion_status": record.get("ingestion_status"),
        "document_id": body.get("document_id"),
        "total_pages": record.get("total_pages"),
        "total_chunks": record.get("total_chunks"),
        "total_embeddings": record.get("total_embeddings"),
        "ingestion": ingestion,
    }


def measure_question(rag, container, document_id, question, call_model, llm_service=None):
    service = llm_service or rag.llm_service
    probe = {
        "bm25_prepare_s": [],
        "hybrid_init_s": [],
        "bm25_search_s": [],
        "semantic_search_s": [],
        "query_embed_s": [],
        "chunk_load_s": [],
        "compose_s": [],
        "llm_s": [],
        "context_chars": None,
        "prompt_chars": None,
    }
    real_from_documents = BM25Retriever.from_documents
    real_init = HybridSearchService.__init__
    real_embed_query = OllamaEmbeddings.embed_query
    real_documents_for = container.vector_store.documents_for
    real_compose = RAGService._compose
    real_generate = service.generate_answer
    invoke_patches = []

    def patch_invoke(cls, bucket):
        if any(patched is cls for patched, _original in invoke_patches):
            return
        original = cls.invoke

        def timed(self, *args, **kwargs):
            started = time.perf_counter()
            try:
                return original(self, *args, **kwargs)
            finally:
                probe[bucket].append(time.perf_counter() - started)

        cls.invoke = timed
        invoke_patches.append((cls, original))

    def timed_from_documents(*args, **kwargs):
        started = time.perf_counter()
        try:
            return real_from_documents(*args, **kwargs)
        finally:
            probe["bm25_prepare_s"].append(time.perf_counter() - started)

    def timed_init(self, *args, **kwargs):
        started = time.perf_counter()
        real_init(self, *args, **kwargs)
        probe["hybrid_init_s"].append(time.perf_counter() - started)
        patch_invoke(type(self.bm25_retriever), "bm25_search_s")
        patch_invoke(type(self.semantic_retriever), "semantic_search_s")

    def timed_embed_query(self, text):
        started = time.perf_counter()
        try:
            return real_embed_query(self, text)
        finally:
            probe["query_embed_s"].append(time.perf_counter() - started)

    def timed_documents_for(target_id):
        started = time.perf_counter()
        try:
            return real_documents_for(target_id)
        finally:
            probe["chunk_load_s"].append(time.perf_counter() - started)

    def timed_generate(question_text, context):
        probe["context_chars"] = len(context)
        probe["prompt_chars"] = len(build_grounded_prompt(question_text, context))
        started = time.perf_counter()
        try:
            return real_generate(question_text, context)
        finally:
            probe["llm_s"].append(time.perf_counter() - started)

    def timed_compose(self, question_text, chunks, figure_flag):
        started = time.perf_counter()
        try:
            return real_compose(self, question_text, chunks, figure_flag)
        finally:
            probe["compose_s"].append(time.perf_counter() - started)

    BM25Retriever.from_documents = timed_from_documents
    HybridSearchService.__init__ = timed_init
    OllamaEmbeddings.embed_query = timed_embed_query
    container.vector_store.documents_for = timed_documents_for
    service.generate_answer = timed_generate
    RAGService._compose = timed_compose
    patch_invoke(BM25Retriever, "bm25_search_s")
    try:
        started = time.perf_counter()
        if call_model:
            answering = RAGService(
                vector_store=container.vector_store,
                registry=container.registry,
                llm_service=service,
            )
            result = answering.answer_document(question, document_id)
            retrieved_chunks = len(result["sources"])
            figure_used = result["figure_retrieval_used"]
            grounding = result["grounding_status"]
        else:
            chunks = container.vector_store.documents_for(document_id)
            result = retrieve_for_document(
                question,
                chunks,
                document_id,
                container.vector_store.client,
                container.vector_store.collection.name,
            )
            retrieved_chunks = len(result["chunks"])
            figure_used = result["figure_retrieval_used"]
            grounding = None
        total_s = time.perf_counter() - started
    finally:
        BM25Retriever.from_documents = real_from_documents
        HybridSearchService.__init__ = real_init
        OllamaEmbeddings.embed_query = real_embed_query
        container.vector_store.documents_for = real_documents_for
        service.generate_answer = real_generate
        RAGService._compose = real_compose
        for cls, original in invoke_patches:
            cls.invoke = original

    llm_s = sum(probe["llm_s"])
    compose_s = sum(probe["compose_s"])
    return {
        "question": question,
        "model": "mock" if isinstance(service, MockAnswerModel) else "ollama",
        "llm_called": call_model and not isinstance(service, MockAnswerModel),
        "mock_llm": isinstance(service, MockAnswerModel),
        "total_s": total_s,
        "chunk_load_s": sum(probe["chunk_load_s"]),
        "bm25_prepare_s": sum(probe["bm25_prepare_s"]),
        "hybrid_init_s": sum(probe["hybrid_init_s"]),
        "bm25_search_s": sum(probe["bm25_search_s"]),
        "semantic_search_s": sum(probe["semantic_search_s"]),
        "query_embedding_s": sum(probe["query_embed_s"]),
        "query_embedding_calls": len(probe["query_embed_s"]),
        "compose_s": compose_s,
        "context_preparation_s": compose_s - llm_s if probe["compose_s"] else None,
        "llm_s": llm_s if probe["llm_s"] else None,
        "context_characters": probe["context_chars"],
        "prompt_characters": probe["prompt_chars"],
        "retrieved_chunks": retrieved_chunks,
        "figure_retrieval_used": figure_used,
        "grounding_status": grounding,
        "notes": [
            "Query embedding time is included in semantic retrieval.",
            "BM25 preparation time is included in hybrid initialization.",
            "Context preparation is compose time minus model time.",
        ],
    }


def measure_preview(documents, runs):
    usable = [document for document in documents if document["role"] != "unavailable"]
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return {
            "status": "not_measured",
            "reason": f"Playwright is not installed ({exc}).",
            "install": (
                "../.venv/bin/pip install playwright && "
                "../.venv/bin/playwright install chromium"
            ),
        }
    if not HARNESS_PATH.is_file():
        return {"status": "not_measured", "reason": f"Missing harness {HARNESS_PATH}"}

    print("Measuring PDF preview", flush=True)
    results = []
    browser_version = None
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as exc:
            return {
                "status": "not_measured",
                "reason": str(exc),
                "install": "../.venv/bin/playwright install chromium",
            }
        browser_version = browser.version
        try:
            for document in usable:
                document_runs = []
                for index in range(runs):
                    print(f"  preview {document['name']} run {index + 1}/{runs}", flush=True)
                    document_runs.append(preview_once(browser, document))
                results.append({
                    "document": public_document(document),
                    "runs": document_runs,
                    "summary": summarize_preview(document_runs),
                })
        finally:
            browser.close()
    return {
        "status": "measured",
        "browser": browser_version,
        "harness": "frontend/scripts/preview-harness.html",
        "viewport": {"width": 1100, "height": 800},
        "documents": results,
    }


def preview_once(browser, document):
    root = Path(tempfile.mkdtemp(prefix="gist-preview-"))
    assert_isolated(root)
    try:
        (root / "pdf.min.mjs").symlink_to(PDFJS_DIR / "pdf.min.mjs")
        (root / "pdf.worker.min.mjs").symlink_to(PDFJS_DIR / "pdf.worker.min.mjs")
        (root / "doc.pdf").symlink_to(document["path"])
        (root / "index.html").write_text(HARNESS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        server = _QuietHandler.serve(root)
        try:
            context = browser.new_context(viewport={"width": 1100, "height": 800})
            page = context.new_page()
            page.goto(server.url, wait_until="domcontentloaded")
            page.wait_for_function(
                "() => window.__gistPreview && window.__gistPreview.done",
                timeout=120000,
            )
            metrics = page.evaluate("() => window.__gistPreview")
            context.close()
        finally:
            server.shutdown()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return preview_record(metrics)


class _QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".pdf": "application/pdf",
    }

    def log_message(self, format, *args):
        return

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    @classmethod
    def serve(cls, directory):
        handler = lambda *args, **kwargs: cls(*args, directory=str(directory), **kwargs)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        server.url = f"http://127.0.0.1:{server.server_address[1]}/"
        return server


def preview_record(metrics):
    marks = metrics["marks"]
    resources = metrics.get("resources") or []
    request_start = min((item["startTime"] for item in resources), default=None)
    first_byte = min(
        (item["responseStart"] for item in resources if item["responseStart"] > 0),
        default=None,
    )
    download_end = max((item["responseEnd"] for item in resources), default=None)
    first = next((item for item in metrics["renderedPages"] if item["page"] == 1), None)
    second = next((item for item in metrics["renderedPages"] if item["page"] == 2), None)
    first_painted = bool(first and first["width"] > 0 and first["height"] > 0)
    second_painted = bool(second and second["width"] > 0 and second["height"] > 0)
    first_visible = marks.get("page_1_render_end") if first_painted and first["visible"] else None
    return {
        "num_pages": metrics["numPages"],
        "pages_rendered": metrics["pagesRendered"],
        "all_pages_rendered": metrics["allPagesRendered"],
        "open_to_pdf_request_ms": request_start,
        "pdf_request_start_ms": request_start,
        "pdfjs_import_ms": marks["pdfjs_import_end"] - marks["pdfjs_import_start"],
        "first_response_byte_ms": first_byte,
        "pdf_download_ms": None if request_start is None or download_end is None else download_end - request_start,
        "pdf_document_loaded_ms": marks["pdf_document_loaded"],
        "get_document_ms": marks["pdf_document_loaded"] - marks["pdf_request_start"],
        "first_page_rendered_ms": first_visible,
        "first_page_visible": bool(first and first["visible"]),
        "second_page_rendered_ms": marks.get("page_2_render_end") if second_painted else None,
        "second_page_visible": bool(second and second["visible"]),
        "all_pages_rendered_ms": marks.get("page_1_render_end") if metrics["allPagesRendered"] else None,
        "preview_usable_ms": first_visible,
        "pdf_requests": len(resources),
        "transfer_bytes": sum(item.get("transferSize") or 0 for item in resources),
    }


def summarize_document(runs):
    def column(path):
        values = []
        for run in runs:
            current = run
            for part in path:
                current = current[part]
            if isinstance(current, (int, float)):
                values.append(current)
        return stats(values)

    def filtered(timing, path):
        values = []
        for run in runs:
            if run.get("ocr_timing") != timing:
                continue
            current = run
            for part in path:
                current = current[part]
            if isinstance(current, (int, float)):
                values.append(current)
        return stats(values)

    return {
        "upload_request": column(["upload", "request_s"]),
        "time_until_ready": column(["upload", "registry_available_s"]),
        "time_until_ready_first": filtered("first_time", ["upload", "registry_available_s"]),
        "time_until_ready_repeat": filtered("cached", ["upload", "registry_available_s"]),
        "ingestion_first_time": filtered("first_time", ["ingestion", "total_s"]),
        "ingestion_repeat": filtered("cached", ["ingestion", "total_s"]),
        "ocr_first_time": filtered("first_time", ["ingestion", "ocr_s"]),
        "ocr_cached": filtered("cached", ["ingestion", "ocr_s"]),
        "file_save": column(["upload", "save_s"]),
        "file_read": column(["file_read_s"]),
        "ingestion_total": column(["ingestion", "total_s"]),
        "pdf_extraction": column(["ingestion", "pdf_extraction_s"]),
        "semantic_chunking": column(["ingestion", "semantic_chunking_s"]),
        "semantic_chunking_embedding": column(["ingestion", "semantic_chunking_embedding_s"]),
        "ocr": column(["ingestion", "ocr_s"]),
        "figure_detection": column(["figure_detection_s"]),
        "embedding": column(["ingestion", "embedding_s"]),
        "embedding_texts_per_second": column(["ingestion", "embedding_texts_per_second"]),
        "vector_storage": column(["ingestion", "vector_storage_s"]),
        "registry": column(["ingestion", "registry_s"]),
        "unaccounted": column(["ingestion", "unaccounted_s"]),
        "question_total": column(["question", "total_s"]),
        "query_embedding": column(["question", "query_embedding_s"]),
        "semantic_search": column(["question", "semantic_search_s"]),
        "bm25_prepare": column(["question", "bm25_prepare_s"]),
        "bm25_search": column(["question", "bm25_search_s"]),
        "llm": column(["question", "llm_s"]),
        "context_preparation": column(["question", "context_preparation_s"]),
        "figure_retrieval_total": column(["figure_retrieval", "total_s"]),
        "mock_question_total": column(["mock_question", "total_s"]),
        "mock_llm": column(["mock_question", "llm_s"]),
    }


def summarize_preview(runs):
    keys = [
        "open_to_pdf_request_ms",
        "pdfjs_import_ms",
        "first_response_byte_ms",
        "pdf_download_ms",
        "pdf_document_loaded_ms",
        "get_document_ms",
        "first_page_rendered_ms",
        "second_page_rendered_ms",
        "preview_usable_ms",
    ]
    return {key: stats([run[key] for run in runs if isinstance(run.get(key), (int, float))]) for key in keys}


def stats(values):
    numbers = [value for value in values if isinstance(value, (int, float))]
    if not numbers:
        return None
    return {
        "runs": numbers,
        "average": mean(numbers),
        "min": min(numbers),
        "max": max(numbers),
        "count": len(numbers),
    }


def analyze(report):
    findings = []
    recommendations = []
    for benchmark in report.get("benchmarks") or []:
        summary = benchmark["summary"]
        name = benchmark["document"]["name"]
        total = _avg(summary, "ingestion_total")
        if not total:
            continue
        stages = [
            ("PDF extraction", _avg(summary, "pdf_extraction")),
            ("Semantic chunking", _avg(summary, "semantic_chunking")),
            ("Figure OCR", _avg(summary, "ocr")),
            ("Embedding generation", _avg(summary, "embedding")),
            ("Vector storage", _avg(summary, "vector_storage")),
            ("Registry write", _avg(summary, "registry")),
        ]
        stages = [(label, value) for label, value in stages if value is not None]
        slowest = max(stages, key=lambda item: item[1])
        findings.append({
            "document": name,
            "slowest_ingestion_stage": slowest[0],
            "slowest_ingestion_s": slowest[1],
            "slowest_ingestion_share": slowest[1] / total,
            "embedding_share": (_avg(summary, "embedding") or 0) / total,
            "chunker_embedding_share": (_avg(summary, "semantic_chunking_embedding") or 0) / total,
            "ocr_share": (_avg(summary, "ocr") or 0) / total,
            "upload_request_s": _avg(summary, "upload_request"),
            "ingestion_total_s": total,
            "question_total_s": _avg(summary, "question_total"),
            "llm_share_of_question": _share(summary, "llm", "question_total"),
            "mock_question_s": _avg(summary, "mock_question_total"),
        })

    preview_findings = []
    preview = report.get("preview") or {}
    if preview.get("status") == "measured":
        for item in preview["documents"]:
            summary = item["summary"]
            usable = _avg_direct(summary, "preview_usable_ms")
            download = _avg_direct(summary, "pdf_download_ms")
            loaded = _avg_direct(summary, "pdf_document_loaded_ms")
            render = None if usable is None or loaded is None else usable - loaded
            preview_findings.append({
                "document": item["document"]["name"],
                "preview_usable_ms": usable,
                "pdf_download_ms": download,
                "first_page_after_document_load_ms": render,
                "all_pages_rendered": False,
            })

    if findings:
        largest = max(findings, key=lambda item: item["slowest_ingestion_s"])
        recommendations.append({
            "order": 1,
            "change": f"Reduce {largest['slowest_ingestion_stage'].lower()} before other ingestion work.",
            "reason": (
                f"On {largest['document']}, {largest['slowest_ingestion_stage']} "
                f"averaged {largest['slowest_ingestion_s']:.2f}s, "
                f"{largest['slowest_ingestion_share'] * 100:.1f}% of ingestion."
            ),
        })
        if any(item["chunker_embedding_share"] > 0.25 for item in findings):
            recommendations.append({
                "order": len(recommendations) + 1,
                "change": "Batch or cache the embedding calls made while semantic chunking chooses breakpoints.",
                "reason": "Semantic chunking spends a large share of ingestion inside nomic-embed-text, separate from the final embed_documents pass.",
            })
        if any(item["embedding_share"] > 0.2 for item in findings):
            recommendations.append({
                "order": len(recommendations) + 1,
                "change": "Batch the final embed_documents pass and reuse vectors when the same chunks are ingested again.",
                "reason": "The final embedding pass is a large share of ingestion on at least one measured PDF.",
            })
        if any(item["ocr_share"] >= 0.1 for item in findings):
            recommendations.append({
                "order": len(recommendations) + 1,
                "change": "Keep the current OCR pages. First-time recognition is still the cache-miss cost, and cached OCR is already short.",
                "reason": "Figure OCR is at least 10% of mixed-run ingestion on a measured PDF. Page skipping was measured earlier and changed the recognized text, so it is not recommended.",
            })
        uploads = [
            run["upload"]
            for benchmark in report.get("benchmarks") or []
            for run in benchmark.get("runs") or []
        ]
        if uploads and all(item.get("response_includes_completed_ingestion") for item in uploads):
            recommendations.append({
                "order": len(recommendations) + 1,
                "change": "Return the upload response after the PDF is saved, and finish ingestion in a background task.",
                "reason": (
                    "The measured upload response includes the full ingestion. "
                    "Background ingestion would shorten the HTTP response. It would not reduce the ingestion work itself."
                ),
            })
    if any((item.get("llm_share_of_question") or 0) >= 0.5 for item in findings):
        recommendations.append({
            "order": len(recommendations) + 1,
            "change": "Treat answer-model latency separately from retrieval. A faster local model, or streaming, would move question latency more than another retrieval change.",
            "reason": "Ollama generation is at least half of measured question time. The mock model isolates this from retrieval.",
        })
    if preview_findings:
        render_bound = [
            item for item in preview_findings
            if (item.get("first_page_after_document_load_ms") or 0) > (item.get("pdf_download_ms") or 0) * 2
        ]
        if render_bound:
            slowest = max(render_bound, key=lambda item: item["first_page_after_document_load_ms"])
            recommendations.append({
                "order": len(recommendations) + 1,
                "change": "Spend preview work on painting the first page, not on the file transfer.",
                "reason": (
                    f"On {slowest['document']}, painting the first page after PDF.js parsed it took "
                    f"{slowest['first_page_after_document_load_ms']:.0f} ms. "
                    f"The PDF transfer was {slowest['pdf_download_ms']:.0f} ms."
                ),
            })
        recommendations.append({
            "order": len(recommendations) + 1,
            "change": "Keep rendering only the visible page and its neighbor.",
            "reason": "The current viewer already leaves later pages as empty slots. Measuring all-page rendering would describe a pipeline this UI does not run.",
        })
    return {
        "ingestion": findings,
        "preview": preview_findings,
        "recommendations": recommendations,
        "incomplete": report.get("status") not in ("complete", "in_progress"),
    }


def _avg(summary, key):
    item = summary.get(key) or {}
    return item.get("average")


def _avg_direct(summary, key):
    item = summary.get(key) or {}
    return item.get("average")


def _share(summary, part, whole):
    part_value = _avg(summary, part)
    whole_value = _avg(summary, whole)
    if not part_value or not whole_value:
        return None
    return part_value / whole_value


def write_reports(report):
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    MARKDOWN_PATH.write_text(render_markdown(report), encoding="utf-8")


def render_markdown(report):
    env = report["environment"]
    lines = [
        "# Gist performance baseline",
        "",
        f"Generated: {report['generated_at']}",
        f"Status: {report['status']}",
        "",
        "These numbers come from the runs recorded in this report. Stages that did not execute are omitted.",
        "",
        "## A. Environment",
        "",
        f"- Operating system: {env.get('os')}",
        f"- Python: {env.get('python')}",
        f"- CPU: {env.get('cpu') or 'unavailable'}",
        f"- Memory: {_memory(env.get('memory_bytes'))}",
        f"- Answer model: {env.get('ollama_model')} (Ollama, not Gemini)",
        f"- Embedding model: {env.get('embedding_model')}",
        f"- PDF viewer: {env.get('pdf_viewer')}",
    ]
    preview = report.get("preview") or {}
    if preview.get("browser"):
        lines.append(f"- Browser: Chromium {preview['browser']}, headless, viewport 1100×800")
    loaded = (env.get("ollama_at_start") or {}).get("models") or []
    if loaded:
        lines.append("- Ollama models loaded before the suite: " + ", ".join(model.get("name") or "" for model in loaded))
    else:
        lines.append("- Ollama models loaded before the suite: none recorded")
    lines.extend(["", "## Documents", ""])
    lines.append("| Role | File | Pages | Size |")
    lines.append("| --- | --- | ---: | ---: |")
    for document in report["documents"]:
        if document["role"] == "unavailable":
            lines.append(f"| large | unavailable |  | {document['reason']} |")
        else:
            lines.append(
                f"| {document['role']} | {document['name']} | {document['pages']} | {_mb(document['bytes'])} |"
            )
    lines.extend(["", "## B. Upload performance", ""])
    upload_rows = [
        run["upload"]
        for benchmark in report.get("benchmarks") or []
        for run in benchmark.get("runs") or []
    ]
    if upload_rows and not any(item.get("response_includes_completed_ingestion") for item in upload_rows):
        lines.append(
            "The upload response returns after the PDF is saved. Its registry status is processing. "
            "Registry success is the time from the request start until ingestion finishes. "
            "The UI label Ready corresponds to registry status success."
        )
    else:
        lines.append(
            "The upload response includes ingestion. `success` is the registry status when the response returns."
        )
    lines.append("")
    lines.append("| File | MB | Save | Ingestion began | Registry success | HTTP response | Runs |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | --- |")
    for benchmark in report.get("benchmarks") or []:
        summary = benchmark["summary"]
        document = benchmark["document"]
        lines.append(
            "| {name} | {mb} | {save} | {began} | {ready} | {response} | {runs} |".format(
                name=document["name"],
                mb=f"{document['megabytes']:.2f}",
                save=_stat(summary, "file_save"),
                began=_run_stat(benchmark, "upload", "ingestion_began_s"),
                ready=_run_stat(benchmark, "upload", "registry_available_s"),
                response=_stat(summary, "upload_request"),
                runs=_run_list(benchmark, "upload", "request_s"),
            )
        )
    if not report.get("benchmarks"):
        lines.append("|  |  |  |  |  |  | not measured |")

    lines.extend(["", "## C. Ingestion performance", ""])
    lines.append("Shares use average stage time divided by average total ingestion time. Figure detection and the standalone file read are outside that total.")
    lines.append("The Figure OCR average mixes one cache miss with later cache hits. First-time and cached times are listed under each file.")
    lines.append("BM25 preparation is absent because ingestion does not build a BM25 index.")
    for benchmark in report.get("benchmarks") or []:
        summary = benchmark["summary"]
        total = _avg(summary, "ingestion_total") or 0
        loaded_runs = [
            "cold" if run.get("cold_embedding") or run.get("cold_answer") else "warm"
            for run in benchmark["runs"]
        ]
        lines.extend(["", f"### {benchmark['document']['name']}", ""])
        if loaded_runs:
            lines.append(
                "Model state before each successful run: "
                + ", ".join(f"run {index + 1} {state}" for index, state in enumerate(loaded_runs))
                + ". A run is cold when nomic-embed-text or llama3.2 was not already loaded in Ollama."
            )
            lines.append("")
        failures = benchmark.get("failed_attempts") or []
        if failures:
            lines.append(
                "Failed attempts are excluded from the averages: "
                + "; ".join(f"attempt {item['attempt']}: {item['error']}" for item in failures)
            )
            lines.append("")
        lines.append("| Stage | Average | Min | Max | Share | Runs |")
        lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
        for label, key in (
            ("PDF extraction", "pdf_extraction"),
            ("Semantic chunking", "semantic_chunking"),
            ("Chunking embeddings (included above)", "semantic_chunking_embedding"),
            ("Figure OCR", "ocr"),
            ("Embedding generation", "embedding"),
            ("Vector storage", "vector_storage"),
            ("Registry write", "registry"),
            ("Unaccounted inside ingestion", "unaccounted"),
            ("Total ingestion", "ingestion_total"),
        ):
            share = "included" if key == "semantic_chunking_embedding" else _percent(
                _avg(summary, key),
                total if key != "ingestion_total" else total,
            )
            lines.append("| " + " | ".join([
                label,
                _stat(summary, key),
                _bound(summary, key, "min"),
                _bound(summary, key, "max"),
                share,
                _numbers((summary.get(key) or {}).get("runs")),
            ]) + " |")
        throughput = summary.get("embedding_texts_per_second")
        if throughput:
            lines.append("")
            lines.append(
                f"Final embedding throughput: average {throughput['average']:.2f} texts/second "
                f"(runs {_numbers(throughput['runs'])})."
            )
        detection = summary.get("figure_detection")
        if detection:
            lines.append(
                f"Separate figure-detection pass: average {detection['average']:.3f}s. "
                "This repeats the `_worth_ocr` check and is not added to the OCR row."
            )
        file_read = summary.get("file_read")
        if file_read:
            lines.append(f"Separate file read: average {file_read['average']:.3f}s. Extraction opens the PDF again.")
        lines.append(
            "First-time figure OCR: "
            + _timing_text(summary, "ocr_first_time")
            + ". Cached figure OCR: "
            + _timing_text(summary, "ocr_cached")
            + "."
        )
        lines.append(
            "First-time ingestion: "
            + _timing_text(summary, "ingestion_first_time")
            + ". Repeat ingestion: "
            + _timing_text(summary, "ingestion_repeat")
            + "."
        )
        lines.append(
            "Time until ready, first trial: "
            + _timing_text(summary, "time_until_ready_first")
            + ". Repeat trials: "
            + _timing_text(summary, "time_until_ready_repeat")
            + "."
        )
        pages = [run.get("ocr_pages") for run in benchmark["runs"]]
        counts = [run.get("ocr_chunks") for run in benchmark["runs"]]
        prefix = [run.get("page4_ocr_contains_prefix") for run in benchmark["runs"]]
        lines.append(
            f"OCR chunks per run: {counts}. OCR pages per run: {pages}. "
            f"Page 4 OCR text contains 'prefix': {prefix}."
        )

    lines.extend(["", "## D. PDF preview performance", ""])
    if preview.get("status") != "measured":
        lines.append(f"Not measured. {preview.get('reason', 'Preview did not run.')}")
        if preview.get("install"):
            lines.append("")
            lines.append(f"Install: `{preview['install']}`")
    else:
        lines.append("Times are milliseconds from navigation start, using the Performance API inside the harness. The viewer paints page 1 and page 2 only.")
        lines.append("")
        lines.append("| File | Download | First byte | PDF.js document | First page visible | Second page | Usable |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for item in preview["documents"]:
            summary = item["summary"]
            lines.append("| " + " | ".join([
                item["document"]["name"],
                _ms(summary, "pdf_download_ms"),
                _ms(summary, "first_response_byte_ms"),
                _ms(summary, "pdf_document_loaded_ms"),
                _ms(summary, "first_page_rendered_ms"),
                _ms(summary, "second_page_rendered_ms"),
                _ms(summary, "preview_usable_ms"),
            ]) + " |")
        lines.append("")
        lines.append("All pages rendered: no. The implementation stops after the current page and one neighbor.")
        lines.append("Download is the transfer duration. The other preview columns are milliseconds after navigation starts.")
        for item in preview["documents"]:
            usable = item["summary"].get("preview_usable_ms") or {}
            second = item["summary"].get("second_page_rendered_ms") or {}
            visible = any(run.get("second_page_visible") for run in item["runs"])
            lines.append(
                f"{item['document']['name']} usable runs: {_numbers(usable.get('runs'))} ms. "
                f"Page 2 render runs: {_numbers(second.get('runs'))} ms."
            )
            if second.get("runs") and not visible:
                lines.append(
                    f"{item['document']['name']}: page 2 is painted below page 1, outside the 800px window, so the first screen shows page 1."
                )

    lines.extend(["", "## E. RAG question-answering performance", ""])
    lines.append("The Ollama rows call llama3.2:1b. The mock row replaces only `generate_answer`. Query embedding is included in semantic retrieval. BM25 preparation is included in hybrid setup and is not part of ingestion.")
    lines.append("")
    lines.append("| File | Chunks | Context chars | Query embed | Semantic | BM25 prepare | BM25 search | Context prep | Ollama | Total | Mock total |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for benchmark in report.get("benchmarks") or []:
        summary = benchmark["summary"]
        question = benchmark["runs"][-1]["question"] if benchmark["runs"] else {}
        lines.append("| " + " | ".join([
            benchmark["document"]["name"],
            str(question.get("retrieved_chunks", "")),
            str(question.get("context_characters", "")),
            _stat(summary, "query_embedding"),
            _stat(summary, "semantic_search"),
            _stat(summary, "bm25_prepare"),
            _stat(summary, "bm25_search"),
            _stat(summary, "context_preparation"),
            _stat(summary, "llm"),
            _stat(summary, "question_total"),
            _stat(summary, "mock_question_total"),
        ]) + " |")
    if not report.get("benchmarks"):
        lines.append("|  |  |  |  |  |  |  |  |  | not measured |  |")
    for benchmark in report.get("benchmarks") or []:
        figure = benchmark["summary"].get("figure_retrieval_total")
        if not figure:
            continue
        lines.append(
            f"{benchmark['document']['name']}: the figure question added one OCR-chunk search and finished retrieval in {figure['average']:.3f}s average "
            f"(runs {_numbers(figure['runs'])}). That path did not call the answer model."
        )

    lines.extend(["", "## F. Bottleneck analysis", ""])
    analysis = report.get("analysis") or {}
    if not analysis.get("ingestion") and not analysis.get("preview"):
        lines.append("No completed measurements are available.")
    for item in analysis.get("ingestion") or []:
        lines.append(
            f"- {item['document']}: the slowest ingestion stage is {item['slowest_ingestion_stage']} "
            f"at {item['slowest_ingestion_s']:.2f}s ({item['slowest_ingestion_share'] * 100:.1f}% of ingestion)."
        )
        lines.append(
            f"- {item['document']}: final embedding generation is {item['embedding_share'] * 100:.1f}% of ingestion. "
            f"Embeddings inside semantic chunking are another {item['chunker_embedding_share'] * 100:.1f}%."
        )
        lines.append(
            f"- {item['document']}: figure OCR is {item['ocr_share'] * 100:.1f}% of ingestion."
        )
        if item.get("llm_share_of_question") is not None:
            lines.append(
                f"- {item['document']}: Ollama generation is {item['llm_share_of_question'] * 100:.1f}% of question time "
                f"({item['question_total_s']:.2f}s total, mock path {item['mock_question_s']:.2f}s)."
            )
    for item in analysis.get("preview") or []:
        render = item.get("first_page_after_document_load_ms")
        render_text = "unavailable" if render is None else f"{render:.0f} ms"
        download_text = "unavailable" if item.get("pdf_download_ms") is None else f"{item['pdf_download_ms']:.0f} ms"
        usable_text = "unavailable" if item.get("preview_usable_ms") is None else f"{item['preview_usable_ms']:.0f} ms"
        lines.append(
            f"- {item['document']} preview becomes usable at {usable_text}. "
            f"PDF transfer is {download_text} and first-page painting after the document loads is {render_text}."
        )
        lines.append(f"- {item['document']}: all pages are not rendered.")
    if report.get("error"):
        lines.extend(["", f"Suite error: {report['error']}"])

    lines.extend(["", "## G. Optimization recommendations", ""])
    recommendations = analysis.get("recommendations") or []
    if not recommendations:
        lines.append("No recommendation is made without a completed measurement.")
    for item in recommendations:
        lines.append(f"{item['order']}. {item['change']} {item['reason']}")
    lines.extend(["", "## H. Comparison with the original baseline", ""])
    lines.extend(baseline_comparison(report))
    lines.extend(["", "## Method notes", ""])
    for note in report.get("methodology") or []:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines)


ORIGINAL_BASELINE = {
    "generated_at": "2026-11-19T00:56:31Z",
    "hardware": "Apple M1, 8 GB, macOS 27.2.1 arm64, Python 3.12.1, Chromium 159.0.8154.6",
    "documents": {
        "sample.pdf": {
            "save_s": 0.007,
            "http_s": 58.686,
            "http_runs": [56.974, 63.820, 55.265],
            "ingestion_s": 58.612,
            "ingestion_runs": [56.942, 63.687, 55.206],
            "extraction_s": 7.310,
            "semantic_chunking_s": 13.257,
            "semantic_chunking_embedding_s": 13.111,
            "ocr_s": 34.716,
            "ocr_runs": [33.595, 38.070, 32.481],
            "embedding_s": 3.170,
            "embedding_texts_per_second": 13.88,
            "vector_s": 0.155,
            "registry_s": 0.003,
            "figure_detection_s": 0.075,
            "ocr_chunks": 5,
            "question_chunks": 3,
            "context_chars": 5873,
            "query_embed_s": 0.031,
            "semantic_s": 0.034,
            "bm25_prepare_s": 0.007,
            "bm25_search_s": 0.001,
            "context_prep_s": 0.001,
            "ollama_s": 3.982,
            "question_s": 4.127,
            "mock_s": 0.072,
            "figure_retrieval_s": 0.573,
            "preview_download_ms": 47,
            "preview_usable_ms": 186,
            "preview_usable_runs": [332.7, 112.0, 112.4],
            "preview_page2_ms": 244,
        },
        "meridian.pdf": {
            "save_s": 0.094,
            "http_s": 134.634,
            "http_runs": [106.081, 122.084, 175.736],
            "ingestion_s": 133.395,
            "ingestion_runs": [105.974, 119.701, 174.510],
            "extraction_s": 33.130,
            "semantic_chunking_s": 18.700,
            "semantic_chunking_embedding_s": 18.399,
            "ocr_s": 72.574,
            "ocr_runs": [64.349, 70.392, 82.979],
            "embedding_s": 7.844,
            "embedding_texts_per_second": 8.41,
            "vector_s": 1.001,
            "registry_s": 0.130,
            "figure_detection_s": 3.206,
            "file_read_s": 0.237,
            "ocr_chunks": 9,
            "ocr_pages": [1, 2, 4, 5, 6, 7, 8, 9, 10],
            "question_chunks": 3,
            "context_chars": 5384,
            "query_embed_s": 1.563,
            "semantic_s": 1.983,
            "bm25_prepare_s": 0.132,
            "bm25_search_s": 0.107,
            "context_prep_s": 0.044,
            "ollama_s": 4.954,
            "question_s": 8.576,
            "mock_s": 1.560,
            "figure_retrieval_s": 3.630,
            "preview_download_ms": 68,
            "preview_usable_ms": 1192,
            "preview_usable_runs": [1247, 985.7, 1342.8],
            "preview_page2_ms": 2542,
            "first_page_paint_after_parse_ms": 1039,
        },
    },
}


def _timing_text(summary, key):
    item = summary.get(key) if summary else None
    if not item:
        return "not_measured"
    return f"average {item['average']:.3f}s (runs {_numbers(item['runs'])})"


def _delta(new, old, unit, digits):
    if new is None or old is None:
        return "not_measured"
    delta = new - old
    if old == 0:
        percent = "not_measured"
    else:
        percent = f"{(delta / old) * 100:+.1f}%"
    return (
        f"{new:.{digits}f}{unit} vs baseline {old:.{digits}f}{unit}, "
        f"{delta:+.{digits}f}{unit} ({percent})"
    )


def baseline_comparison(report):
    lines = [
        f"Original baseline generated {ORIGINAL_BASELINE['generated_at']} on {ORIGINAL_BASELINE['hardware']}.",
        "That upload call blocked until ingestion finished, figure OCR was not cached, and sample run 1 was cold because Ollama had no models loaded.",
        "There is no PDF of about 50 pages. The large-document row is not_measured.",
        "A negative change is a shorter time.",
        "",
    ]
    by_name = {
        benchmark["document"]["name"]: benchmark
        for benchmark in report.get("benchmarks") or []
    }
    preview_by_name = {}
    preview = report.get("preview") or {}
    if preview.get("status") == "measured":
        for item in preview.get("documents") or []:
            preview_by_name[item["document"]["name"]] = item
    for name, baseline in ORIGINAL_BASELINE["documents"].items():
        lines.append(f"### {name}")
        lines.append("")
        benchmark = by_name.get(name)
        summary = benchmark.get("summary") if benchmark else None
        if not summary:
            lines.append("New ingestion measurements: not_measured")
            lines.append("")
            continue
        question = benchmark["runs"][-1]["question"] if benchmark.get("runs") else {}
        lines.append(
            "First-time ingestion: "
            + _delta(_avg(summary, "ingestion_first_time"), baseline["ingestion_s"], "s", 3)
        )
        lines.append(
            "Repeat ingestion: "
            + _delta(_avg(summary, "ingestion_repeat"), baseline["ingestion_s"], "s", 3)
        )
        lines.append(
            "Upload HTTP response: "
            + _delta(_avg(summary, "upload_request"), baseline["http_s"], "s", 3)
            + ". The baseline response included ingestion. This response returns after the file is saved."
        )
        lines.append(
            "Time until ready, first trial: "
            + _delta(_avg(summary, "time_until_ready_first"), baseline["http_s"], "s", 3)
        )
        lines.append(
            "Time until ready, repeat trials: "
            + _delta(_avg(summary, "time_until_ready_repeat"), baseline["http_s"], "s", 3)
        )
        lines.append(
            "First-time figure OCR: "
            + _delta(_avg(summary, "ocr_first_time"), baseline["ocr_s"], "s", 3)
        )
        lines.append(
            "Cached figure OCR: "
            + _delta(_avg(summary, "ocr_cached"), baseline["ocr_s"], "s", 3)
        )
        lines.append(
            "Semantic chunking: "
            + _delta(_avg(summary, "semantic_chunking"), baseline["semantic_chunking_s"], "s", 3)
        )
        preview_item = preview_by_name.get(name)
        usable = None
        if preview_item:
            usable = _avg_direct(preview_item["summary"], "preview_usable_ms")
        lines.append(
            "First-page usable preview: "
            + _delta(usable, baseline["preview_usable_ms"], " ms", 0)
        )
        lines.append(
            f"Retrieval observables for '{NORMAL_QUESTION}': "
            f"chunks {question.get('retrieved_chunks', 'not_measured')} vs baseline {baseline['question_chunks']}, "
            f"context characters {question.get('context_characters', 'not_measured')} vs baseline {baseline['context_chars']}. "
            "Graded relevance on the 17-question set was not re-scored in this suite."
        )
        lines.append(
            f"OCR chunks this run: {[run.get('ocr_chunks') for run in benchmark['runs']]} "
            f"vs baseline {baseline['ocr_chunks']}. "
            f"OCR pages: {[run.get('ocr_pages') for run in benchmark['runs']]}."
        )
        if name == "meridian.pdf":
            lines.append(
                "Page 4 OCR contains 'prefix': "
                + str([run.get("page4_ocr_contains_prefix") for run in benchmark["runs"]])
                + ". The baseline requirement is that this stays true."
            )
        lines.append("")
    return lines


def _memory(value):
    if not value:
        return "unavailable"
    return f"{value / (1024 ** 3):.1f} GB"


def _mb(value):
    return f"{value / (1024 * 1024):.2f} MB"


def _stat(summary, key):
    item = summary.get(key)
    if not item:
        return "—"
    return f"{item['average']:.3f}s"


def _bound(summary, key, bound):
    item = summary.get(key)
    if not item:
        return "—"
    return f"{item[bound]:.3f}s"


def _percent(part, whole):
    if part is None or not whole:
        return "—"
    return f"{part / whole * 100:.1f}%"


def _numbers(values):
    if not values:
        return "—"
    return ", ".join(f"{value:.3f}" for value in values)


def _run_stat(benchmark, section, key):
    values = [run[section][key] for run in benchmark["runs"] if isinstance(run[section].get(key), (int, float))]
    if not values:
        return "—"
    return f"{mean(values):.3f}s"


def _run_list(benchmark, section, key):
    values = [run[section][key] for run in benchmark["runs"] if isinstance(run[section].get(key), (int, float))]
    return _numbers(values)


def _ms(summary, key):
    item = summary.get(key)
    if not item:
        return "—"
    return f"{item['average']:.0f} ms"


def assert_isolated(path):
    resolved = Path(path).resolve()
    for forbidden in (PRODUCTION_CHROMA, PRODUCTION_UPLOADS, PRODUCTION_REGISTRY):
        if resolved == forbidden or forbidden in resolved.parents:
            raise RuntimeError(f"Refusing to write benchmark data under {forbidden}")


if __name__ == "__main__":
    sys.exit(main())
