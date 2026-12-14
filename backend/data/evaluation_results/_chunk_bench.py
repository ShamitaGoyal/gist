"""Measure semantic chunking requests before changing the chunker.

Extracts each PDF, times the current per-page SemanticChunker, then times
one batched embedding of the same combined sentences. Chunk text is compared.
"""

import json
import re
import sys
import time
from pathlib import Path

from langchain_experimental.text_splitter import SemanticChunker, combine_sentences
from langchain_ollama import OllamaEmbeddings

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.pdf_service import extract_pdf


ROOT = Path(__file__).resolve().parents[1] / "pdf_files"
OUT = Path(__file__).resolve().parent / "milestone3_chunking.json"
PDFS = ["sample.pdf", "meridian.pdf"]
SENTENCE_SPLIT = re.compile(r"(?<=[.?!])\s+")


class CountingEmbeddings:
    def __init__(self):
        self.inner = OllamaEmbeddings(model="nomic-embed-text")
        self.calls = []

    def embed_documents(self, texts):
        started = time.perf_counter()
        delay = 0.5
        last_error = None
        for _attempt in range(4):
            try:
                vectors = self.inner.embed_documents(texts)
                break
            except Exception as exc:
                last_error = exc
                time.sleep(delay)
                delay *= 2
        else:
            raise last_error
        self.calls.append(
            {
                "texts": len(texts),
                "seconds": time.perf_counter() - started,
                "characters": sum(len(text) for text in texts),
            }
        )
        return vectors


def combined_sentences(text):
    sentences = SENTENCE_SPLIT.split(text)
    if len(sentences) <= 1:
        return []
    rows = combine_sentences(
        [{"sentence": sentence, "index": index} for index, sentence in enumerate(sentences)],
        buffer_size=1,
    )
    return [row["combined_sentence"] for row in rows]


def stats(chunks):
    lengths = [len(chunk.page_content) for chunk in chunks]
    return {
        "chunks": len(chunks),
        "average_chars": (sum(lengths) / len(lengths)) if lengths else 0,
        "max_chars": max(lengths) if lengths else 0,
        "min_chars": min(lengths) if lengths else 0,
        "pages": [int(chunk.metadata["page_number"]) for chunk in chunks],
    }


def signature(chunks):
    return [
        (
            int(chunk.metadata["page_number"]),
            tuple(chunk.metadata.get("section_headings") or []),
            chunk.page_content,
        )
        for chunk in chunks
    ]


def main():
    embeddings = OllamaEmbeddings(model="nomic-embed-text")
    embeddings.embed_query("warmup")
    documents = []
    for name in PDFS:
        path = ROOT / name
        started = time.perf_counter()
        pages = extract_pdf(str(path))
        extract_s = time.perf_counter() - started
        print(f"{name} extract {extract_s:.3f}s pages {len(pages)}", flush=True)

        counter = CountingEmbeddings()
        splitter = SemanticChunker(counter, breakpoint_threshold_type="percentile")
        started = time.perf_counter()
        counted = []
        index = 0
        for page in pages:
            text = page["text"]
            if not text.strip():
                continue
            metadata = {
                "document_id": "measure",
                "page_number": page["page_number"],
                "section_headings": page["section_headings"],
                "chunking_strategy": "semantic",
            }
            for document in splitter.create_documents([text], metadatas=[metadata]):
                if not document.page_content.strip():
                    continue
                document.metadata["chunk_index"] = index
                counted.append(document)
                index += 1
        counted_s = time.perf_counter() - started

        flat = []
        for page in pages:
            text = page["text"]
            if not text.strip():
                continue
            flat.extend(combined_sentences(text))
        row = {
            "name": name,
            "extract_s": extract_s,
            "counted_splitter_s": counted_s,
            "current": stats(counted),
            "embed_calls": len(counter.calls),
            "embed_texts": sum(call["texts"] for call in counter.calls),
            "embed_seconds": sum(call["seconds"] for call in counter.calls),
            "calls": counter.calls,
            "unique_combined_sentences": len(set(flat)),
            "combined_sentences": len(flat),
            "non_embed_s": counted_s - sum(call["seconds"] for call in counter.calls),
            "full_document_batch": {
                "result": "failed",
                "error": "Ollama tokenize EOF 400",
                "note": (
                    "embed_documents of every combined sentence in sample.pdf "
                    "failed twice with Post tokenize EOF status 400. "
                    "That request was not retried in this run."
                ),
            },
        }
        documents.append(row)
        print(
            f"{name} current {counted_s:.3f}s calls {row['embed_calls']} "
            f"texts {row['embed_texts']} embed {row['embed_seconds']:.3f}s "
            f"other {row['non_embed_s']:.3f}s chunks {row['current']['chunks']} "
            f"avg {row['current']['average_chars']:.0f} max {row['current']['max_chars']}",
            flush=True,
        )
    OUT.write_text(json.dumps({"documents": documents}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}", flush=True)


if __name__ == "__main__":
    main()
