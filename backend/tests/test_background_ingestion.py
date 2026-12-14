"""Upload returns after save. Ingestion finishes on a single in-process queue.

Run from the backend directory:

    python3 tests/test_background_ingestion.py
"""

import sys
import tempfile
import threading
import time
from pathlib import Path

import chromadb
import pymupdf
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.application import create_app
from app.api.container import build_container
from app.services.document_registry import DocumentRegistry
from app.services.ingestion_service import IngestionError, IngestionService
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore


BACKEND_ROOT = Path(__file__).resolve().parents[1]
CHROMA_PATH = BACKEND_ROOT / "data" / "chroma_db"
PDF_TEXT = "Meridian describes overview detail interfaces through a declarative specification."


class FakeEmbeddings:
    def embed_documents(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]


def production_count():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_collection("gist_documents").count()


def write_pdf(path, text):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    document.save(path)
    document.close()


def make_client(directory):
    store = VectorStore(client=chromadb.EphemeralClient(), collection_name="background_ingestion")
    registry = DocumentRegistry(directory / "document_registry.json")
    ingestion = IngestionService(
        embedding_service=FakeEmbeddings(),
        vector_store=store,
        registry=registry,
        ocr_enabled=False,
    )
    rag = RAGService(vector_store=store, registry=registry, llm_service=object())
    container = build_container(
        registry=registry,
        vector_store=store,
        ingestion=ingestion,
        rag=rag,
        upload_dir=directory / "uploads",
        max_upload_bytes=2_000_000,
    )
    return TestClient(create_app(container)), container, store


def upload(client, path):
    started = time.perf_counter()
    with path.open("rb") as handle:
        response = client.post(
            "/api/documents/upload",
            files={"file": (path.name, handle, "application/pdf")},
        )
    elapsed = time.perf_counter() - started
    assert response.status_code == 201, response.text
    return response.json(), elapsed


def wait_for_terminal(client, document_id, timeout=20):
    deadline = time.perf_counter() + timeout
    detail = None
    while time.perf_counter() < deadline:
        response = client.get(f"/api/documents/{document_id}")
        assert response.status_code == 200, response.text
        detail = response.json()
        if detail["ingestion_status"] in {"success", "failed"}:
            return detail
        time.sleep(0.02)
    raise AssertionError(detail)


def test_upload_returns_before_ingestion_and_pdf_stays_available():
    directory = Path(tempfile.mkdtemp())
    path = directory / "sample.pdf"
    write_pdf(path, PDF_TEXT)
    client, container, store = make_client(directory)
    release = threading.Event()
    entered = threading.Event()
    original = container.ingestion.ingest_document

    def blocked(pdf_path, document_id):
        entered.set()
        assert release.wait(10)
        return original(pdf_path, document_id)

    container.ingestion.ingest_document = blocked
    try:
        body, http_s = upload(client, path)
        assert body["ingestion_status"] == "processing", body
        assert body["total_chunks"] == 0
        assert entered.wait(5)
        during = client.get(f"/api/documents/{body['document_id']}")
        assert during.json()["ingestion_status"] == "processing"
        pdf = client.get(f"/api/documents/{body['document_id']}/file")
        assert pdf.status_code == 200
        assert pdf.headers["content-type"].startswith("application/pdf")
        assert pdf.content.startswith(b"%PDF")
        rejected = client.post(
            f"/api/documents/{body['document_id']}/ask",
            json={"question": "What does Meridian describe?"},
        )
        assert rejected.status_code == 409, rejected.text
        assert store.documents_for(body["document_id"]) == []
        release.set()
        ready_started = time.perf_counter()
        detail = wait_for_terminal(client, body["document_id"])
        ready_s = time.perf_counter() - ready_started
        assert detail["ingestion_status"] == "success", detail
        assert detail["total_chunks"] > 0
        assert store.documents_for(body["document_id"])
        print(
            f"http_upload_s={http_s:.4f} processing_held_then_ready_s={ready_s:.4f} "
            f"response_status=processing final_status=success"
        )
    finally:
        release.set()
        container.ingestion_queue.wait(timeout=10)
        client.close()


def test_failure_records_error_and_blocks_questions():
    directory = Path(tempfile.mkdtemp())
    path = directory / "broken.pdf"
    write_pdf(path, PDF_TEXT)
    client, container, store = make_client(directory)

    def fail(pdf_path, document_id):
        raise RuntimeError("figure pass failed")

    container.ingestion.ingest_document = fail
    try:
        body, _elapsed = upload(client, path)
        assert container.ingestion_queue.wait(timeout=10)
        detail = client.get(f"/api/documents/{body['document_id']}").json()
        assert detail["ingestion_status"] == "failed", detail
        assert "figure pass failed" in (detail["error"] or "")
        stored = container.registry.get_document(body["document_id"])
        assert stored["ingestion_status"] == "failed"
        assert "figure pass failed" in stored["error"]
        rejected = client.post(
            f"/api/documents/{body['document_id']}/ask",
            json={"question": "What does Meridian describe?"},
        )
        assert rejected.status_code == 409, rejected.text
        assert store.documents_for(body["document_id"]) == []
        pdf = client.get(f"/api/documents/{body['document_id']}/file")
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF")
        print("Failed ingestion kept the PDF, recorded the error, and hid the document from RAG.")
    finally:
        client.close()


def test_single_job_and_duplicate_submit():
    directory = Path(tempfile.mkdtemp())
    first_path = directory / "one.pdf"
    second_path = directory / "two.pdf"
    write_pdf(first_path, PDF_TEXT + " First copy.")
    write_pdf(second_path, PDF_TEXT + " Second copy.")
    client, container, _store = make_client(directory)
    release = threading.Event()
    entered = threading.Event()
    state = {"inside": 0, "max": 0}
    lock = threading.Lock()
    original = container.ingestion.ingest_document

    def blocked(pdf_path, document_id):
        with lock:
            state["inside"] += 1
            state["max"] = max(state["max"], state["inside"])
        entered.set()
        assert release.wait(10)
        try:
            return original(pdf_path, document_id)
        finally:
            with lock:
                state["inside"] -= 1

    container.ingestion.ingest_document = blocked
    try:
        first, _elapsed = upload(client, first_path)
        assert entered.wait(5)
        second, _elapsed = upload(client, second_path)
        with lock:
            assert state["inside"] == 1
            assert state["max"] == 1
        assert first["document_id"] != second["document_id"]
        release.set()
        assert container.ingestion_queue.wait(timeout=20)
        assert state["max"] == 1
        assert wait_for_terminal(client, first["document_id"])["ingestion_status"] == "success"
        assert wait_for_terminal(client, second["document_id"])["ingestion_status"] == "success"

        calls = []
        hold = threading.Event()
        started = threading.Event()

        def once(pdf_path, document_id):
            calls.append(document_id)
            started.set()
            assert hold.wait(10)
            return original(pdf_path, document_id)

        container.ingestion.ingest_document = once
        assert container.ingestion_queue.submit(str(first_path), "same-document")
        assert started.wait(5)
        assert container.ingestion_queue.submit(str(first_path), "same-document") is False
        hold.set()
        assert container.ingestion_queue.wait(timeout=10)
        assert calls == ["same-document"]
        print("One ingestion ran at a time, and a duplicate submit was ignored.")
    finally:
        release.set()
        container.ingestion_queue.wait(timeout=10)
        client.close()


def test_failed_replacement_keeps_previous_index():
    directory = Path(tempfile.mkdtemp())
    alpha_path = directory / "alpha.pdf"
    beta_path = directory / "beta.pdf"
    write_pdf(alpha_path, PDF_TEXT + " Alpha original.")
    write_pdf(beta_path, PDF_TEXT + " UNIQUE_ZEBRA_TOKEN belongs to beta.")
    _client, container, store = make_client(directory)
    try:
        container.ingestion.ingest_document(str(alpha_path), "alpha")
        container.ingestion.ingest_document(str(beta_path), "beta")
        alpha_before = [item.page_content for item in store.documents_for("alpha")]
        beta_before = [item.page_content for item in store.documents_for("beta")]
        assert alpha_before
        assert any("UNIQUE_ZEBRA_TOKEN" in text for text in beta_before)

        def fail_replace(chunks, embeddings):
            raise RuntimeError("replace failed")

        store.replace_document = fail_replace
        container.registry.record_processing("alpha", str(alpha_path))
        assert container.ingestion_queue.submit(str(alpha_path), "alpha")
        assert container.ingestion_queue.wait(timeout=20)
        assert [item.page_content for item in store.documents_for("alpha")] == alpha_before
        assert [item.page_content for item in store.documents_for("beta")] == beta_before
        record = container.registry.get_document("alpha")
        assert record["ingestion_status"] == "success", record
        assert "replace failed" in record["error"]
        print("A failed replacement restored the successful status and kept the previous index.")
    finally:
        container.ingestion_queue.wait(timeout=5)


def test_direct_ingestion_error_still_fails():
    directory = Path(tempfile.mkdtemp())
    registry = DocumentRegistry(directory / "document_registry.json")
    store = VectorStore(client=chromadb.EphemeralClient(), collection_name="direct_failure")
    service = IngestionService(
        embedding_service=FakeEmbeddings(),
        vector_store=store,
        registry=registry,
        ocr_enabled=False,
    )
    try:
        service.ingest_document(str(directory / "missing.pdf"), "alpha")
    except IngestionError as exc:
        assert "PDF not found" in str(exc)
    else:
        raise AssertionError("A missing PDF should fail ingestion")
    failed = registry.get_document("alpha")
    assert failed["ingestion_status"] == "failed"
    print("A direct ingestion failure is still marked failed.")


def main():
    count_before = production_count()
    test_upload_returns_before_ingestion_and_pdf_stays_available()
    test_failure_records_error_and_blocks_questions()
    test_single_job_and_duplicate_submit()
    test_failed_replacement_keeps_previous_index()
    test_direct_ingestion_error_still_fails()
    count_after = production_count()
    if count_before != count_after:
        raise AssertionError(
            f"Production collection changed: {count_before} to {count_after}"
        )
    print(f"gist_documents: {count_before} before, {count_after} after")
    print("Passed.")


if __name__ == "__main__":
    main()
