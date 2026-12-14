"""Architecture graphs stay on one document and a fake model.

Run from the backend directory:

    python3 tests/test_architecture.py
"""

import json
import sys
import tempfile
from pathlib import Path

import chromadb
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.application import create_app
from app.api.container import build_container
from app.schemas.architecture import (
    MAX_NODES,
    ArchitectureEdge,
    ArchitectureGraph,
    ArchitectureNode,
    GenerationMetadata,
    SourceReference,
)
from app.services.architecture_service import (
    ArchitectureService,
    RawConcept,
    RawRelationship,
    assemble_graph,
    concepts_from_payload,
    merge_concepts,
    parse_model_json,
    prompt_chunks,
    select_chunks,
    supporting_window,
)
from app.services.document_registry import DocumentRegistry
from app.services.ingestion_service import IngestionService
from app.services.llm_providers import GeminiLimitError
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore


BACKEND_ROOT = Path(__file__).resolve().parents[1]
CHROMA_PATH = BACKEND_ROOT / "data" / "chroma_db"
PASSAGE = "Meridian maps attributes through a declarative specification."
OTHER_SECRET = "UNIQUE_OTHER_DOCUMENT_SECRET stays in the other document."
FRAMEWORK = "The design framework organizes overview-detail interfaces."
FRAMEWORK_AGAIN = "The design framework organizes overview-detail interfaces across views."


class ScriptedLLM:
    provider_name = "ollama"

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []
        self.options = []

    def generate_text(self, prompt, **kwargs):
        self.prompts.append(prompt)
        self.options.append(kwargs)
        if not self.responses:
            raise RuntimeError("no scripted response")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def generate_answer(self, question, context):
        return PASSAGE

    def generate_explanation(self, selected_text, context):
        return selected_text

    def generate_suggestions(self, excerpt):
        return "What does Meridian map?\nHow is the specification declarative?\nWhich interfaces does the paper discuss?"

    def get_gemini_usage(self):
        return {}


class Chunk:
    def __init__(self, document_id, index, page, text):
        self.page_content = text
        self.metadata = {
            "document_id": document_id,
            "chunk_index": index,
            "page_number": page,
        }


def production_count():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_collection("gist_documents").count()


def source(chunk_id, text):
    return {"chunk_id": chunk_id, "supporting_text": text}


def concept_payload(*concepts, description=""):
    return json.dumps({"document_description": description, "concepts": list(concepts)})


def concept(label, kind, description, chunk_id, text, importance=0.5, extra_sources=None):
    sources = [source(chunk_id, text)]
    if extra_sources:
        sources = extra_sources + sources
    return {
        "label": label,
        "type": kind,
        "description": description,
        "importance": importance,
        "sources": sources,
    }


def relationship_payload(*items):
    return json.dumps({"relationships": list(items)})


def relationship(source_label, target_label, name, evidence, chunk_id):
    return {
        "source_label": source_label,
        "target_label": target_label,
        "relationship": name,
        "evidence": evidence,
        "chunk_id": chunk_id,
        "page_number": 99,
    }


def metadata():
    return GenerationMetadata(
        provider="ollama",
        status="ready",
        batches=1,
        concept_calls=1,
        relationship_calls=1,
        merged_concepts=0,
        discarded_relationships=0,
    )


def sample_node(node_id="meridian"):
    return ArchitectureNode(
        id=node_id,
        label="Meridian",
        type="system",
        description=PASSAGE,
        importance=0.8,
        sources=[
            SourceReference(page_number=4, chunk_id="meridian_0", supporting_text=PASSAGE)
        ],
    )


def test_schema_rejects_invalid_graphs():
    node = sample_node()
    other = sample_node("specification")
    with_duplicate_nodes = {
        "document_id": "meridian",
        "title": "Meridian",
        "nodes": [node, node],
        "edges": [],
        "metadata": metadata(),
    }
    self_edge = ArchitectureEdge(
        id="loop",
        source="meridian",
        target="meridian",
        relationship="uses",
        evidence=PASSAGE,
        page_number=4,
        chunk_id="meridian_0",
    )
    missing_edge = ArchitectureEdge(
        id="missing",
        source="meridian",
        target="absent",
        relationship="uses",
        evidence=PASSAGE,
        page_number=4,
        chunk_id="meridian_0",
    )
    for payload in (
        with_duplicate_nodes,
        {"document_id": "meridian", "title": "Meridian", "nodes": [node], "edges": [self_edge], "metadata": metadata()},
        {"document_id": "meridian", "title": "Meridian", "nodes": [node, other], "edges": [missing_edge], "metadata": metadata()},
    ):
        try:
            ArchitectureGraph(**payload)
        except ValidationError:
            continue
        raise AssertionError("Invalid graph was accepted")
    try:
        ArchitectureEdge(
            id="empty",
            source="meridian",
            target="specification",
            relationship="uses",
            evidence="   ",
            page_number=4,
            chunk_id="meridian_0",
        )
    except ValidationError:
        pass
    else:
        raise AssertionError("Blank evidence was accepted")
    print("Schema rejected duplicate nodes, bad edges, and blank evidence.")


def test_parsing_and_merging():
    fenced = parse_model_json("```json\n{\"concepts\":[]}\n```")
    assert fenced == {"concepts": []}
    truncated = parse_model_json(
        '{"document_description":"","concepts":[{"label":"Meridian","type":"system","description":"'
        + PASSAGE
        + '","importance":0.8},{"label":"Cut"'
    )
    assert truncated["concepts"][0]["label"] == "Meridian"
    assert len(truncated["concepts"]) == 1
    try:
        parse_model_json("not json")
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid JSON was accepted")

    dropped = concepts_from_payload(
        {
            "concepts": [
                concept("Introduction", "topic", "A section.", "meridian_0", PASSAGE)
            ]
        }
    )
    assert dropped == []

    first = RawConcept("Design framework", "concept", FRAMEWORK, 0.4, [source("meridian_0", FRAMEWORK)])
    second = RawConcept("the design framework", "concept", FRAMEWORK_AGAIN, 0.7, [source("meridian_1", FRAMEWORK_AGAIN)])
    merged, absorbed = merge_concepts([first, second])
    assert absorbed == 1
    assert len(merged) == 1
    assert len(merged[0].sources) == 2
    assert merged[0].importance == 0.7

    embedding_model = RawConcept(
        "Model",
        "technology",
        "The model stores embeddings.",
        0.5,
        [source("meridian_0", "The model stores embeddings.")],
    )
    interface_model = RawConcept(
        "Model",
        "method",
        "The model describes an interface.",
        0.5,
        [source("meridian_1", "The model describes an interface.")],
    )
    separate, absorbed_none = merge_concepts([embedding_model, interface_model])
    assert absorbed_none == 0
    assert len(separate) == 2
    print("Duplicate concepts merged, and different meanings stayed separate.")


def test_assembly_keeps_only_supported_edges():
    chunks = [
        Chunk("meridian", 0, 4, PASSAGE),
        Chunk("meridian", 1, 5, FRAMEWORK),
    ]
    concepts = [
        RawConcept("Meridian", "system", PASSAGE, 0.9, [source("meridian_0", PASSAGE), source("other_0", OTHER_SECRET)]),
        RawConcept("Declarative specification", "method", PASSAGE, 0.5, [source("meridian_0", PASSAGE)]),
        RawConcept("Design framework", "concept", FRAMEWORK, 0.4, [source("meridian_1", FRAMEWORK)]),
    ]
    relationships = [
        RawRelationship("Meridian", "Declarative specification", "uses", PASSAGE, "meridian_0"),
        RawRelationship("Meridian", "Declarative specification", "uses", PASSAGE, "meridian_0"),
        RawRelationship("Meridian", "Missing concept", "uses", PASSAGE, "meridian_0"),
        RawRelationship("Meridian", "Design framework", "uses", "Bananas are unrelated to this passage.", "meridian_0"),
        RawRelationship("Meridian", "Meridian", "uses", PASSAGE, "meridian_0"),
        RawRelationship("Meridian", "Declarative specification", "uses", PASSAGE, "other_0"),
    ]
    graph = assemble_graph(
        document_id="meridian",
        title="Meridian",
        description="A note about bananas.",
        concepts=concepts,
        relationships=relationships,
        chunks=chunks,
        provider="ollama",
        batches=1,
        concept_calls=1,
        relationship_calls=1,
        merged_concepts=0,
    )
    assert graph.description == ""
    assert [node.id for node in graph.nodes] == ["meridian", "declarative-specification", "design-framework"]
    assert len(graph.edges) == 1
    edge = graph.edges[0]
    assert edge.source == "meridian"
    assert edge.target == "declarative-specification"
    assert edge.page_number == 4
    assert edge.chunk_id == "meridian_0"
    assert graph.metadata.discarded_relationships == 5
    assert all(item.chunk_id != "other_0" for node in graph.nodes for item in node.sources)
    crowded = [
        RawConcept(f"Concept {index}", "concept", PASSAGE, (30 - index) / 30, [source("meridian_0", PASSAGE)])
        for index in range(30)
    ]
    capped = assemble_graph(
        document_id="meridian",
        title="Meridian",
        description="",
        concepts=crowded,
        relationships=[],
        chunks=chunks[:1],
        provider="ollama",
        batches=1,
        concept_calls=1,
        relationship_calls=0,
        merged_concepts=0,
    )
    assert len(capped.nodes) == MAX_NODES
    print("Assembly kept one supported edge and capped the graph.")


def test_quotes_keep_whole_sentences():
    text = (
        "Earlier note about something else. "
        "Meridian is a design framework for creating overview-detail interfaces (ODIs) that are malleable by default. "
        "Traditionally, designers and developers build interfaces using their respective tools, but this separation makes it difficult to transfer designs across teams. "
        "At the same time the paper continues with a much longer sentence that should stay out of a short quote because it does not fit."
    )
    quote = supporting_window(text, "Meridian", limit=280)
    assert quote.startswith("Meridian is a design framework")
    assert quote.endswith("teams.")
    assert not quote.startswith("idian")
    assert "At the same" not in quote
    assert len(quote) <= 280

    marked = (
        "Prior note. <! -- End of picture text --> **Figure 1: Meridian is a design framework.** "
        "Developers configure a fixed overview (e.g. the layout) before release."
    )
    figure = supporting_window(marked, "Meridian", limit=280)
    assert figure.startswith("Figure 1: Meridian is a design framework.")
    assert "End of picture" not in figure
    overview = supporting_window(marked, "Developers", limit=280)
    assert overview == "Developers configure a fixed overview (e.g. the layout) before release."
    title = (
        "Overview-Detail Interfaces Bryan Min University of California, San Diego, "
        "and the author list continues without a period for a long title block. "
        "Meridian is a design framework for creating overview-detail interfaces (ODIs) that are malleable by default."
    )
    explained = supporting_window(title, "Overview-Detail Interfaces", limit=120)
    assert explained.startswith("Meridian is a design framework")
    assert explained.endswith("default.")
    print("Quotes start and end on sentence boundaries.")


def test_long_documents_are_sampled():
    chunks = [Chunk("meridian", index, 1, f"Chunk {index} discusses retention.") for index in range(10)]
    selected = select_chunks(chunks, 4)
    assert [chunk.metadata["chunk_index"] for chunk in selected] == [0, 3, 6, 9]
    long_chunks = [Chunk("meridian", index, 1, "word " * 500) for index in range(10)]
    trimmed = prompt_chunks(long_chunks, 7000)
    assert len(trimmed) == 2
    assert sum(len(chunk.page_content) for chunk in trimmed) <= 7000
    print("Long documents keep an even sample, then a short prompt.")


def seed(store, registry, directory, document_id, texts):
    directory.mkdir(parents=True, exist_ok=True)
    pdf_path = directory / f"{document_id}.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    registry.record_success(document_id, str(pdf_path), 1, len(texts), len(texts))
    store.replace_document(
        [
            Document(
                page_content=text,
                metadata={
                    "document_id": document_id,
                    "chunk_index": index,
                    "page_number": 4,
                    "source_type": "pdf_extraction",
                    "section_headings": "Notes",
                },
            )
            for index, text in enumerate(texts)
        ],
        [[0.1, 0.2, 0.3] for _ in texts],
    )


def test_http_graph(directory):
    store = VectorStore(client=chromadb.EphemeralClient(), collection_name="architecture_test")
    registry = DocumentRegistry(directory / "document_registry.json")
    seed(store, registry, directory, "meridian", [PASSAGE])
    seed(store, registry, directory, "other", [OTHER_SECRET])
    registry.record_processing("pending", str(directory / "pending.pdf"))
    registry.record_success("empty", str(directory / "empty.pdf"), 1, 0, 0)
    llm = ScriptedLLM(
        [
            json.dumps(
                {
                    "document_description": PASSAGE,
                    "concepts": [
                        {
                            "label": "Meridian",
                            "type": "system",
                            "description": PASSAGE,
                            "importance": 0.9,
                            "sources": [source("other_0", OTHER_SECRET)],
                        },
                        {
                            "label": "Declarative specification",
                            "type": "method",
                            "description": PASSAGE,
                            "importance": 0.4,
                        },
                        {
                            "label": "Bananas",
                            "type": "concept",
                            "description": "A fruit that is not in the document.",
                            "importance": 0.1,
                        },
                    ],
                    "relationships": [
                        {
                            "source_label": "Meridian",
                            "target_label": "Declarative specification",
                            "relationship": "uses",
                        }
                    ],
                }
            )
        ]
    )
    client = TestClient(
        create_app(
            build_container(
                registry=registry,
                vector_store=store,
                ingestion=IngestionService(vector_store=store, registry=registry, ocr_enabled=False),
                rag=RAGService(vector_store=store, registry=registry, llm_service=llm),
                upload_dir=directory / "uploads",
                max_upload_bytes=2_000_000,
                llm_service=llm,
            )
        )
    )
    missing = client.post("/api/documents/does-not-exist/architecture")
    assert missing.status_code == 404, missing.text
    pending = client.post("/api/documents/pending/architecture")
    assert pending.status_code == 409, pending.text
    empty = client.post("/api/documents/empty/architecture")
    assert empty.status_code == 409, empty.text

    created = client.post("/api/documents/meridian/architecture")
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["document_id"] == "meridian"
    assert body["title"] == "meridian"
    assert body["description"] == PASSAGE
    assert body["metadata"]["status"] == "ready"
    assert body["metadata"]["provider"] == "ollama"
    assert body["metadata"]["concept_calls"] == 1
    assert body["metadata"]["relationship_calls"] == 0
    assert [node["id"] for node in body["nodes"]] == ["meridian", "declarative-specification"]
    assert body["nodes"][0]["sources"][0]["page_number"] == 4
    assert body["nodes"][0]["sources"][0]["chunk_id"] == "meridian_0"
    assert body["edges"][0]["source"] == "meridian"
    assert body["edges"][0]["target"] == "declarative-specification"
    assert body["edges"][0]["page_number"] == 4
    assert OTHER_SECRET not in created.text
    assert all(OTHER_SECRET not in prompt for prompt in llm.prompts)

    again = client.post("/api/documents/meridian/architecture")
    assert again.status_code == 200, again.text
    assert len(llm.prompts) == 1
    assert llm.options == [{"max_output_tokens": 800, "json_mode": True}]
    print("HTTP graph stayed on the selected document and was reused.")


def test_model_failures(directory):
    store = VectorStore(client=chromadb.EphemeralClient(), collection_name="architecture_failures")
    registry = DocumentRegistry(directory / "failures.json")
    seed(store, registry, directory, "meridian", [PASSAGE, FRAMEWORK])
    seed(store, registry, directory, "blank", ["A short note about nothing particular."])
    seed(store, registry, directory, "broken", [PASSAGE])
    seed(store, registry, directory, "limited", [PASSAGE])

    grounded = ScriptedLLM(
        [
            json.dumps(
                {
                    "document_description": "",
                    "concepts": [
                        {"label": "Meridian", "type": "system", "description": PASSAGE, "importance": 0.8},
                        {"label": "Design framework", "type": "concept", "description": FRAMEWORK, "importance": 0.4},
                        {"label": "Bananas", "type": "concept", "description": "A fruit.", "importance": 0.2},
                    ],
                    "relationships": [
                        {
                            "source_label": "Meridian",
                            "target_label": "Design framework",
                            "relationship": "uses",
                        }
                    ],
                }
            )
        ]
    )
    service = ArchitectureService(
        vector_store=store,
        registry=registry,
        llm_service=grounded,
    )
    graph = service.generate("meridian")
    assert [node.label for node in graph.nodes] == ["Meridian", "Design framework"]
    assert graph.edges == []
    assert graph.nodes[0].sources[0].chunk_id == "meridian_0"
    assert graph.nodes[1].sources[0].chunk_id == "meridian_1"
    assert len(grounded.prompts) == 1
    service.generate("meridian")
    assert len(grounded.prompts) == 1

    invalid = ScriptedLLM(["not json"])
    invalid_service = ArchitectureService(
        vector_store=store,
        registry=registry,
        llm_service=invalid,
    )
    try:
        invalid_service.generate("broken")
    except Exception as exc:
        assert type(exc).__name__ == "ArchitectureGenerationError"
    else:
        raise AssertionError("Invalid JSON produced a graph")

    empty_concepts = ScriptedLLM(['{"document_description":"","concepts":[]}'])
    empty_service = ArchitectureService(
        vector_store=store,
        registry=registry,
        llm_service=empty_concepts,
    )
    empty_graph = empty_service.generate("blank")
    assert empty_graph.nodes == []
    assert empty_graph.metadata.status == "insufficient_concepts"

    failing = ScriptedLLM([RuntimeError("model unavailable")])
    failing_service = ArchitectureService(
        vector_store=store,
        registry=registry,
        llm_service=failing,
    )
    try:
        failing_service.generate("broken")
    except Exception as exc:
        assert type(exc).__name__ == "ArchitectureGenerationError"
    else:
        raise AssertionError("A model failure produced a graph")

    limited = ScriptedLLM([GeminiLimitError("limit")])
    limited_service = ArchitectureService(
        vector_store=store,
        registry=registry,
        llm_service=limited,
    )
    client = TestClient(
        create_app(
            build_container(
                registry=registry,
                vector_store=store,
                ingestion=IngestionService(vector_store=store, registry=registry, ocr_enabled=False),
                rag=RAGService(vector_store=store, registry=registry, llm_service=limited),
                upload_dir=directory / "uploads",
                max_upload_bytes=2_000_000,
                llm_service=limited,
            )
        )
    )
    # The container builds its own service, so call the prepared one through a dedicated client.
    limited_client = TestClient(
        create_app(
            build_container(
                registry=registry,
                vector_store=store,
                ingestion=IngestionService(vector_store=store, registry=registry, ocr_enabled=False),
                rag=RAGService(vector_store=store, registry=registry, llm_service=limited),
                upload_dir=directory / "limited-uploads",
                max_upload_bytes=2_000_000,
                llm_service=limited,
            )
        )
    )
    # build_container wraps the same llm, but not limited_service. Use the client.
    del client
    del limited_service
    response = limited_client.post("/api/documents/limited/architecture")
    assert response.status_code == 429, response.text

    runtime_client = TestClient(
        create_app(
            build_container(
                registry=registry,
                vector_store=store,
                ingestion=IngestionService(vector_store=store, registry=registry, ocr_enabled=False),
                rag=RAGService(vector_store=store, registry=registry, llm_service=failing),
                upload_dir=directory / "runtime-uploads",
                max_upload_bytes=2_000_000,
                llm_service=failing,
            )
        )
    )
    failed = runtime_client.post("/api/documents/broken/architecture")
    assert failed.status_code == 500, failed.text
    assert failed.json()["error"] == "Architecture generation failed."
    print("Invalid, empty, and failed model responses stayed explicit.")


def main():
    count_before = production_count()
    test_schema_rejects_invalid_graphs()
    test_parsing_and_merging()
    test_assembly_keeps_only_supported_edges()
    test_quotes_keep_whole_sentences()
    test_long_documents_are_sampled()
    directory = Path(tempfile.mkdtemp())
    test_http_graph(directory)
    test_model_failures(directory / "failures")
    count_after = production_count()
    if count_before != count_after:
        raise AssertionError(f"Production collection changed: {count_before} to {count_after}")
    print(f"gist_documents: {count_before} before, {count_after} after")
    print("Passed.")


if __name__ == "__main__":
    main()
