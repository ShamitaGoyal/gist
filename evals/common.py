"""Shared pieces for the retrieval evaluation.

These helpers read the production Chroma collection. They do not write it.
The two papers that were not already indexed are stored under evals/chroma.
"""

import csv
import hashlib
import inspect
import json
import random
import sys
from pathlib import Path

import chromadb


REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
EVALS = REPO / "evals"
DATASET_PATH = EVALS / "dataset.json"
RETRIEVAL_CSV = EVALS / "retrieval_results.csv"
RETRIEVAL_SUMMARY = EVALS / "retrieval_summary.json"
CONFIG_PATH = EVALS / "config.json"
UNANSWERABLE_CSV = EVALS / "unanswerable_results.csv"
GUARDRAIL_CSV = EVALS / "unanswerable_guardrail.csv"
GUARDRAIL_REPORT = EVALS / "guardrail_report.json"
PRODUCTION_CHROMA = BACKEND / "data" / "chroma_db"
EVAL_CHROMA = EVALS / "chroma"
PRODUCTION_COLLECTION = "gist_documents"
EVAL_COLLECTION = "gist_eval"

sys.path.insert(0, str(BACKEND))

from app.services.grounding import INSUFFICIENT_MESSAGE, build_grounded_prompt


SEED = 0
K = 5
RRF_C = 60
RRF_WEIGHTS = (0.5, 0.5)
EMBEDDING_MODEL = "nomic-embed-text"
MIN_TEXT_CHARS = 80

PAPERS = (
    {
        "paper_id": "meridian",
        "title": "Meridian: A Design Framework for Malleable Overview-Detail Interfaces",
        "filename": "articles/meridian.pdf",
        "document_id": "28da82f07d4e40238670a5724e6e639d",
        "store": "production",
    },
    {
        "paper_id": "synthesizing",
        "title": "Modeling and Synthesizing Idiopathic Facial Paralysis",
        "filename": "articles/Synthesizing.pdf",
        "document_id": "1b662ff4601e46868024184a09910280",
        "store": "production",
    },
    {
        "paper_id": "embeddings",
        "title": "Embeddings and Vector Databases With ChromaDB",
        "filename": "articles/Embeddings and Vector Databases With ChromaDB – Real Python.pdf",
        "document_id": "d5fca2942787460db31213346aac5018",
        "store": "production",
    },
    {
        "paper_id": "ed",
        "title": "It's Definitely Been a Journey: A Qualitative Study on How Women with Eating Disorders Use Weight Loss Apps",
        "filename": "articles/ED.pdf",
        "document_id": "ed-eikey-reddy",
        "store": "eval",
    },
    {
        "paper_id": "disentangling",
        "title": "Disentangling Threads: Exploring the Potential of LLM-Supported Discussion Forum Analysis for Community Insight",
        "filename": "articles/disentangling _threads.pdf",
        "document_id": "disentangling-threads",
        "store": "eval",
    },
)

_COLLECTIONS = {}


def load_dataset():
    if not DATASET_PATH.is_file():
        raise SystemExit(f"Missing {DATASET_PATH}")
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def require_verified(dataset):
    if dataset.get("status") != "verified":
        raise SystemExit(
            "evals/dataset.json is not verified. "
            "Read the questions, fix them, set status to \"verified\", and say so."
        )


def production_collection():
    if "production" not in _COLLECTIONS:
        client = chromadb.PersistentClient(path=str(PRODUCTION_CHROMA))
        _COLLECTIONS["production"] = client.get_collection(PRODUCTION_COLLECTION)
    return _COLLECTIONS["production"]


def eval_collection():
    if "eval" not in _COLLECTIONS:
        if "chroma_db" in str(EVAL_CHROMA):
            raise RuntimeError("Refusing to open the production Chroma directory for eval writes")
        client = chromadb.PersistentClient(path=str(EVAL_CHROMA))
        _COLLECTIONS["eval"] = client.get_or_create_collection(EVAL_COLLECTION)
    return _COLLECTIONS["eval"]


def collection_for(paper):
    if paper["store"] == "production":
        return production_collection()
    if paper["store"] == "eval":
        return eval_collection()
    raise ValueError(f"Unknown store for {paper['paper_id']}")


def _number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def load_chunks(paper):
    """Return one paper's chunks, sorted by chunk index, from the store it lives in."""

    stored = collection_for(paper).get(
        where={"document_id": paper["document_id"]},
        include=["documents", "metadatas"],
    )
    chunks = []
    ids = stored.get("ids") or []
    documents = stored.get("documents") or []
    metadatas = stored.get("metadatas") or []
    for chunk_id, text, metadata in zip(ids, documents, metadatas):
        metadata = dict(metadata or {})
        metadata["chunk_index"] = _number(metadata.get("chunk_index"))
        metadata["page_number"] = _number(metadata.get("page_number"), 1)
        chunks.append(
            {
                "chunk_id": chunk_id,
                "text": text or "",
                "metadata": metadata,
                "document_id": paper["document_id"],
            }
        )
    chunks.sort(key=lambda chunk: (chunk["metadata"]["chunk_index"], chunk["chunk_id"]))
    return chunks


def is_text_chunk(chunk):
    return chunk["metadata"].get("source_type") != "ocr_figure"


def reference_chunk(chunk):
    """Bibliography blocks make poor gold passages."""

    text = chunk["text"].lower()
    if "references" in text[:160]:
        return True
    return text.count("[") >= 5 and ("doi" in text or "pp." in text or "proc." in text)


def sample_text_chunks(chunks, count, rng):
    pool = [
        chunk
        for chunk in chunks
        if is_text_chunk(chunk)
        and len(chunk["text"].strip()) >= MIN_TEXT_CHARS
        and not reference_chunk(chunk)
    ]
    if len(pool) < count:
        raise ValueError(
            f"Need {count} text chunks of at least {MIN_TEXT_CHARS} characters, found {len(pool)}"
        )
    return rng.sample(pool, count)


def locate_passage(chunk, passage):
    """Return the exact slice of chunk that matches passage, ignoring only whitespace differences."""

    if not passage or not chunk:
        return None
    if passage in chunk:
        return passage
    target = " ".join(passage.split())
    if not target:
        return None
    folded = []
    indexes = []
    pending_space = False
    for index, character in enumerate(chunk):
        if character.isspace():
            pending_space = bool(folded)
            continue
        if pending_space:
            folded.append(" ")
            indexes.append(index)
            pending_space = False
        folded.append(character)
        indexes.append(index)
    start = "".join(folded).find(target)
    if start < 0:
        return None
    end = start + len(target) - 1
    return chunk[indexes[start]:indexes[end] + 1]


def is_hit(gold_ids, retrieved_ids, k=K):
    gold = set(gold_ids)
    return int(any(chunk_id in gold for chunk_id in retrieved_ids[:k]))


def rrf_fuse(ranked_lists, weights=RRF_WEIGHTS, c=RRF_C, k=K):
    """Weighted reciprocal rank fusion. Score is weight / (rank + c), rank starts at 1."""

    if len(ranked_lists) != len(weights):
        raise ValueError("Each rank list needs one weight")
    scores = {}
    for ranked, weight in zip(ranked_lists, weights):
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (rank + c)
    ordered = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    chosen = ordered[:k]
    return chosen, [scores[chunk_id] for chunk_id in chosen]


def keyword_rank(chunks, question, k=K):
    """BM25 over these chunks. rank_bm25 scores, same whitespace split as BM25Retriever."""

    from langchain_core.documents import Document
    from langchain_community.retrievers import BM25Retriever

    documents = [
        Document(page_content=chunk["text"], metadata={"chunk_id": chunk["chunk_id"]})
        for chunk in chunks
    ]
    retriever = BM25Retriever.from_documents(documents, k=min(k, len(documents)))
    scores = retriever.vectorizer.get_scores(retriever.preprocess_func(question))
    order = sorted(
        range(len(documents)),
        key=lambda index: (-float(scores[index]), documents[index].metadata["chunk_id"]),
    )
    chosen = order[:k]
    return (
        [documents[index].metadata["chunk_id"] for index in chosen],
        [float(scores[index]) for index in chosen],
    )


def semantic_rank(paper, chunks, question, k=K):
    """Top chunks by Chroma distance. The production 0.75 cutoff is not applied."""

    from app.services.embedding_service import EmbeddingService

    if not chunks:
        return [], []
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    embedding = EmbeddingService().embed_query(question)
    found = collection_for(paper).query(
        query_embeddings=[embedding],
        n_results=min(k, len(chunks)),
        where={"document_id": paper["document_id"]},
        include=["distances"],
    )
    ids = list(found["ids"][0])
    distances = [float(value) for value in found["distances"][0]]
    paired = [
        (chunk_id, distance)
        for chunk_id, distance in zip(ids, distances)
        if chunk_id in by_id
    ]
    return [chunk_id for chunk_id, _distance in paired], [distance for _chunk_id, distance in paired]


def hybrid_rank(semantic_ids, keyword_ids, k=K):
    return rrf_fuse((keyword_ids, semantic_ids), weights=RRF_WEIGHTS, c=RRF_C, k=k)


def chunks_by_id(chunks):
    return {chunk["chunk_id"]: chunk for chunk in chunks}


def context_from_ids(chunks, chunk_ids):
    lookup = chunks_by_id(chunks)
    parts = []
    for chunk_id in chunk_ids:
        chunk = lookup.get(chunk_id)
        if chunk is None:
            continue
        page = chunk["metadata"].get("page_number") or 1
        parts.append(f"Chunk {chunk_id}, page {page}:\n{chunk['text']}")
    return "\n\n".join(parts)


def passages_with_scores(chunks, chunk_ids, scores):
    lookup = chunks_by_id(chunks)
    rows = []
    for chunk_id, score in zip(chunk_ids, scores):
        chunk = lookup.get(chunk_id)
        rows.append(
            {
                "chunk_id": chunk_id,
                "score": score,
                "page_number": None if chunk is None else chunk["metadata"].get("page_number"),
                "text": "" if chunk is None else chunk["text"],
            }
        )
    return rows


def auto_declined(answer):
    """True when the answer says the retrieved paper text does not contain the information."""

    text = " ".join((answer or "").split())
    if not text:
        return False
    if INSUFFICIENT_MESSAGE in text:
        return True
    folded = text.lower()
    phrases = (
        "does not contain",
        "doesn't contain",
        "do not contain",
        "does not include",
        "doesn't include",
        "not enough information",
        "no information in",
        "not in the paper",
        "not in the document",
        "not in the retrieved",
    )
    return any(phrase in folded for phrase in phrases)


def prompt_sha256():
    return hashlib.sha256(inspect.getsource(build_grounded_prompt).encode()).hexdigest()


def write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(fieldnames=fieldnames, f=handle)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def paper_by_id(dataset):
    return {paper["paper_id"]: paper for paper in dataset["papers"]}


def rng():
    return random.Random(SEED)
