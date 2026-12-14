"""Explain a selected passage without calling a real model.

Run from the backend directory:

    python3 tests/test_explain.py
"""

import sys
import tempfile
from pathlib import Path

import chromadb
from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.application import create_app
from app.api.container import build_container
from app.services.document_registry import DocumentRegistry
from app.services.ingestion_service import IngestionService
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore
from fastapi.testclient import TestClient


BACKEND_ROOT = Path(__file__).resolve().parents[1]
CHROMA_PATH = BACKEND_ROOT / "data" / "chroma_db"
PASSAGE = "Meridian maps attributes through a declarative specification."
OTHER_SECRET = "UNIQUE_OTHER_DOCUMENT_SECRET"


class FakeLLM:
    provider_name = "ollama"

    def __init__(self, fail=False):
        self.fail = fail
        self.contexts = []
        self.passages = []

    def generate_answer(self, question, context):
        return PASSAGE

    def generate_explanation(self, selected_text, context):
        if self.fail:
            raise RuntimeError("model unavailable")
        self.passages.append(selected_text)
        self.contexts.append(context)
        if not context.strip():
            return "This passage does not provide enough information to explain further."
        return f"{selected_text} It describes the interface in simpler words."

    def get_gemini_usage(self):
        return {}


def production_count():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_collection("gist_documents").count()


def chunk(document_id, index, text):
    return Document(
        page_content=text,
        metadata={
            "document_id": document_id,
            "chunk_index": index,
            "page_number": 4,
            "source_type": "pdf_extraction",
            "section_headings": "Notes",
        },
    )


def seed(store, registry, directory, document_id, text):
    directory.mkdir(parents=True, exist_ok=True)
    pdf_path = directory / f"{document_id}.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    registry.record_success(document_id, str(pdf_path), 1, 1, 1)
    store.replace_document([chunk(document_id, 0, text)], [[0.1, 0.2, 0.3]])


def make_client(directory, llm, retrieved):
    store = VectorStore(
        client=chromadb.EphemeralClient(),
        collection_name="explain_test",
    )
    registry = DocumentRegistry(directory / "document_registry.json")
    seed(store, registry, directory, "meridian", PASSAGE)
    seed(store, registry, directory, "other", OTHER_SECRET)
    registry.record_processing("pending", str(directory / "pending.pdf"))

    import app.services.rag_service as rag_module

    def fake_retrieve(question, chunks, document_id, chroma_client, collection_name, top_k=3):
        assert document_id == "meridian" or document_id == "other"
        return {"chunks": retrieved(document_id), "figure_retrieval_used": False}

    rag_module.retrieve_for_document = fake_retrieve
    rag = RAGService(vector_store=store, registry=registry, llm_service=llm)
    container = build_container(
        registry=registry,
        vector_store=store,
        ingestion=IngestionService(
            vector_store=store,
            registry=registry,
            ocr_enabled=False,
        ),
        rag=rag,
        upload_dir=directory / "uploads",
        max_upload_bytes=2_000_000,
        llm_service=llm,
    )
    return TestClient(create_app(container)), llm


def main():
    count_before = production_count()
    directory = Path(tempfile.mkdtemp())
    own = chunk("meridian", 0, PASSAGE)
    foreign = chunk("other", 0, OTHER_SECRET)
    llm = FakeLLM()
    client, llm = make_client(directory, llm, lambda document_id: [foreign, own])

    missing = client.post(
        "/api/documents/does-not-exist/explain",
        json={"selected_text": PASSAGE, "page_number": 4},
    )
    assert missing.status_code == 404, missing.text

    empty = client.post(
        "/api/documents/meridian/explain",
        json={"selected_text": "   ", "page_number": 4},
    )
    assert empty.status_code == 422, empty.text

    pending = client.post(
        "/api/documents/pending/explain",
        json={"selected_text": PASSAGE, "page_number": 1},
    )
    assert pending.status_code == 409, pending.text

    explained = client.post(
        "/api/documents/meridian/explain",
        json={
            "selected_text": PASSAGE,
            "page_number": 4,
            "surrounding_context": "Nearby sentence about attributes.",
        },
    )
    assert explained.status_code == 200, explained.text
    body = explained.json()
    assert body["document_id"] == "meridian"
    assert body["page_number"] == 4
    assert body["selected_text"] == PASSAGE
    assert "simpler words" in body["explanation"]
    assert body["sources"]
    assert all(source["document_id"] == "meridian" for source in body["sources"])
    assert OTHER_SECRET not in llm.contexts[-1]
    assert OTHER_SECRET not in body["explanation"]
    print("Valid explanation stayed on the selected document.")

    llm.contexts.clear()
    client.app.state.container.rag.explain_passage  # bound method uses patched retrieve
    import app.services.rag_service as rag_module

    rag_module.retrieve_for_document = lambda *args, **kwargs: {
        "chunks": [],
        "figure_retrieval_used": False,
    }
    missing_context = client.post(
        "/api/documents/meridian/explain",
        json={"selected_text": PASSAGE, "page_number": 4},
    )
    assert missing_context.status_code == 200, missing_context.text
    missing_body = missing_context.json()
    assert missing_body["sources"] == []
    assert missing_body["grounding_status"] == "insufficient_context"
    assert llm.contexts[-1] == ""
    print("Missing retrieval context returned no sources.")

    failing = FakeLLM(fail=True)
    failed_client, _failed_llm = make_client(directory / "fail", failing, lambda document_id: [own])
    # make_client patches the module again. Point it at a raising model.
    failed = failed_client.post(
        "/api/documents/meridian/explain",
        json={"selected_text": PASSAGE, "page_number": 4},
    )
    assert failed.status_code == 500, failed.text
    assert failed.json()["error"] == "Explanation generation failed."
    print("LLM failure returned a safe error.")

    count_after = production_count()
    if count_before != count_after:
        raise AssertionError(
            f"Production collection changed: {count_before} to {count_after}"
        )
    print(f"gist_documents: {count_before} before, {count_after} after")
    print("Passed.")


if __name__ == "__main__":
    main()
