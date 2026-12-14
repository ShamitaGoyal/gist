"""Starter questions come from one document and a fake model.

Run from the backend directory:

    python3 tests/test_suggestions.py
"""

import sys
import tempfile
from pathlib import Path

import chromadb
from fastapi.testclient import TestClient
from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.application import create_app
from app.api.container import build_container
from app.services.document_registry import DocumentRegistry
from app.services.ingestion_service import IngestionService
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore


BACKEND_ROOT = Path(__file__).resolve().parents[1]
CHROMA_PATH = BACKEND_ROOT / "data" / "chroma_db"
PASSAGE = "Meridian maps attributes through a declarative specification."
OTHER_SECRET = "UNIQUE_OTHER_DOCUMENT_SECRET"


class FakeLLM:
    provider_name = "ollama"

    def __init__(self):
        self.excerpts = []

    def generate_suggestions(self, excerpt):
        self.excerpts.append(excerpt)
        return (
            "What does Meridian map?\n"
            "How is the specification declarative?\n"
            "Which interfaces does the paper discuss?\n"
        )

    def generate_answer(self, question, context):
        return PASSAGE

    def generate_explanation(self, selected_text, context):
        return selected_text

    def get_gemini_usage(self):
        return {}


def production_count():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_collection("gist_documents").count()


def seed(store, registry, directory, document_id, text):
    directory.mkdir(parents=True, exist_ok=True)
    pdf_path = directory / f"{document_id}.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    registry.record_success(document_id, str(pdf_path), 1, 1, 1)
    store.replace_document(
        [
            Document(
                page_content=text,
                metadata={
                    "document_id": document_id,
                    "chunk_index": 0,
                    "page_number": 1,
                    "source_type": "pdf_extraction",
                    "section_headings": "Notes",
                },
            )
        ],
        [[0.1, 0.2, 0.3]],
    )


def main():
    count_before = production_count()
    directory = Path(tempfile.mkdtemp())
    store = VectorStore(client=chromadb.EphemeralClient(), collection_name="suggestion_test")
    registry = DocumentRegistry(directory / "document_registry.json")
    seed(store, registry, directory, "meridian", PASSAGE)
    seed(store, registry, directory, "other", OTHER_SECRET)
    registry.record_processing("pending", str(directory / "pending.pdf"))
    llm = FakeLLM()
    rag = RAGService(vector_store=store, registry=registry, llm_service=llm)
    client = TestClient(
        create_app(
            build_container(
                registry=registry,
                vector_store=store,
                ingestion=IngestionService(vector_store=store, registry=registry, ocr_enabled=False),
                rag=rag,
                upload_dir=directory / "uploads",
                max_upload_bytes=2_000_000,
                llm_service=llm,
            )
        )
    )

    missing = client.get("/api/documents/does-not-exist/suggestions")
    assert missing.status_code == 404, missing.text
    pending = client.get("/api/documents/pending/suggestions")
    assert pending.status_code == 409, pending.text

    suggested = client.get("/api/documents/meridian/suggestions")
    assert suggested.status_code == 200, suggested.text
    body = suggested.json()
    assert body["document_id"] == "meridian"
    assert body["questions"] == [
        "What does Meridian map?",
        "How is the specification declarative?",
        "Which interfaces does the paper discuss?",
    ]
    assert OTHER_SECRET not in llm.excerpts[-1]
    assert PASSAGE in llm.excerpts[-1]

    again = client.get("/api/documents/meridian/suggestions")
    assert again.status_code == 200
    assert len(llm.excerpts) == 1
    print("Suggestions stayed on the selected document and were reused.")

    count_after = production_count()
    if count_before != count_after:
        raise AssertionError(f"Production collection changed: {count_before} to {count_after}")
    print(f"gist_documents: {count_before} before, {count_after} after")
    print("Passed.")


if __name__ == "__main__":
    main()
