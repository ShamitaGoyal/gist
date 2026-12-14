"""Score semantic, BM25, and hybrid retrieval at k=5.

Run from the repository root after evals/dataset.json has status "verified":

    .venv/bin/python evals/run_retrieval.py

This does not generate answers and does not write the production Chroma collection.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault(
    "GEMINI_USAGE_PATH",
    str(Path(__file__).resolve().parents[1] / "backend" / "data" / "gemini_usage.json"),
)

import common
from app.services.llm_service import load_env_file


FIELDS = (
    "question_id",
    "paper_id",
    "config",
    "gold_chunk_ids",
    "retrieved_chunk_ids",
    "scores",
    "hit",
)


def retrieval_rows(dataset):
    papers = common.paper_by_id(dataset)
    cached = {}
    rows = []
    for question in dataset["questions"]:
        if not question["answerable"]:
            continue
        paper = papers[question["paper_id"]]
        if paper["paper_id"] not in cached:
            cached[paper["paper_id"]] = common.load_chunks(paper)
        chunks = cached[paper["paper_id"]]
        semantic_ids, semantic_scores = common.semantic_rank(paper, chunks, question["question"])
        keyword_ids, keyword_scores = common.keyword_rank(chunks, question["question"])
        hybrid_ids, hybrid_scores = common.hybrid_rank(semantic_ids, keyword_ids)
        configs = (
            ("semantic", semantic_ids, semantic_scores),
            ("keyword", keyword_ids, keyword_scores),
            ("hybrid", hybrid_ids, hybrid_scores),
        )
        gold_ids = list(question["gold_chunk_ids"])
        for name, chunk_ids, scores in configs:
            rows.append(
                {
                    "question_id": question["id"],
                    "paper_id": question["paper_id"],
                    "config": name,
                    "gold_chunk_ids": json.dumps(gold_ids),
                    "retrieved_chunk_ids": json.dumps(chunk_ids),
                    "scores": json.dumps(scores),
                    "hit": common.is_hit(gold_ids, chunk_ids),
                }
            )
        print(f"{question['id']} retrieved", flush=True)
    return rows


def summary_from_csv(path):
    rows = common.read_csv(path)
    grouped = {}
    for row in rows:
        grouped.setdefault(row["config"], []).append(int(row["hit"]))
    hit_rate = {}
    hit_counts = {}
    for config, hits in grouped.items():
        if not hits:
            raise SystemExit(f"No rows for {config}")
        hit_counts[config] = sum(hits)
        hit_rate[config] = hit_counts[config] / len(hits)
    return {
        "n_answerable": len(next(iter(grouped.values()))) if grouped else 0,
        "k": common.K,
        "hits": hit_counts,
        "hit_rate_at_5": hit_rate,
    }


def write_config(dataset, summary):
    load_env_file()
    provider = os.getenv("LLM_PROVIDER", "ollama")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash") if provider == "gemini" else os.getenv("OLLAMA_MODEL", "llama3.2:1b")
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "seed": common.SEED,
        "k": common.K,
        "rrf_c": common.RRF_C,
        "rrf_weights": list(common.RRF_WEIGHTS),
        "rrf_order": ["keyword", "semantic"],
        "embedding_model": common.EMBEDDING_MODEL,
        "chunking": {
            "strategy": "semantic",
            "breakpoint_threshold_type": "percentile",
            "embedding_model": common.EMBEDDING_MODEL,
        },
        "semantic_distance_cutoff": None,
        "production_distance_cutoff_unchanged": 0.75,
        "production_k_unchanged": 3,
        "keyword": "rank_bm25.BM25Okapi via langchain BM25Retriever, whitespace split",
        "figure_ocr_extra": False,
        "llm_provider": provider,
        "llm_model": model,
        "temperature": 0,
        "prompt_sha256": common.prompt_sha256(),
        "generation_calls": 0,
        "papers": dataset["papers"],
        "hit_rate_at_5": summary["hit_rate_at_5"],
        "n_answerable": summary["n_answerable"],
    }
    common.CONFIG_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def print_table(summary):
    print("config     hit_rate@5    hits")
    total = summary["n_answerable"]
    for config in ("semantic", "keyword", "hybrid"):
        rate = summary["hit_rate_at_5"][config]
        hits = summary["hits"][config]
        print(f"{config:<10} {rate:.4f}        {hits}/{total}")


def main():
    dataset = common.load_dataset()
    common.require_verified(dataset)
    rows = retrieval_rows(dataset)
    common.write_csv(common.RETRIEVAL_CSV, FIELDS, rows)
    summary = summary_from_csv(common.RETRIEVAL_CSV)
    common.RETRIEVAL_SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_config(dataset, summary)
    print_table(summary)
    print(f"Wrote {common.RETRIEVAL_CSV}")


if __name__ == "__main__":
    main()
