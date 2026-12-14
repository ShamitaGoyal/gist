"""Generate answers for the verified unanswerable questions.

Run from the repository root:

    .venv/bin/python evals/run_unanswerable.py

Uses the model, prompt, and k recorded in evals/config.json.
manual_label is left blank. The script stops if the calls would pass the
local Gemini daily cap. It does not fall back to Ollama.
"""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault(
    "GEMINI_USAGE_PATH",
    str(Path(__file__).resolve().parents[1] / "backend" / "data" / "gemini_usage.json"),
)
os.environ["GEMINI_MAX_RETRIES"] = "0"

import common
from app.services.llm_providers import GeminiAPIError, GeminiLimitError, LLMResponseError
from app.services.llm_service import LLMService


FIELDS = (
    "question_id",
    "config",
    "retrieved_passages",
    "generated_answer",
    "auto_declined",
    "manual_label",
)
CONFIGS = ("semantic", "hybrid")


def require_budget(llm, needed):
    gemini = getattr(llm, "_gemini", None)
    if gemini is None:
        return
    today = gemini.usage.requests_today()
    if today + needed > gemini.daily_limit:
        raise SystemExit(
            "Stopping before generation. "
            f"This run needs {needed} Gemini calls and {today} have already been used "
            f"against the local daily cap of {gemini.daily_limit}. "
            "Ollama was not used as a substitute."
        )


def wait_for_minute(llm):
    gemini = getattr(llm, "_gemini", None)
    if gemini is None:
        return
    while gemini.usage.requests_last_minute() >= gemini.minute_limit:
        time.sleep(5)


def ranks_for(config, paper, chunks, question):
    semantic_ids, semantic_scores = common.semantic_rank(paper, chunks, question)
    if config == "semantic":
        return semantic_ids, semantic_scores
    keyword_ids, _keyword_scores = common.keyword_rank(chunks, question)
    return common.hybrid_rank(semantic_ids, keyword_ids)


def require_same_config():
    recorded = json.loads(common.CONFIG_PATH.read_text(encoding="utf-8"))
    provider = os.getenv("LLM_PROVIDER", "ollama")
    model = os.getenv("GEMINI_MODEL", "") if provider == "gemini" else os.getenv("OLLAMA_MODEL", "")
    if provider != recorded["llm_provider"] or model != recorded["llm_model"]:
        raise SystemExit(
            f"The current model is {provider}/{model}, "
            f"but evals/config.json records {recorded['llm_provider']}/{recorded['llm_model']}."
        )
    if recorded.get("temperature") != 0 or recorded.get("k") != common.K:
        raise SystemExit("evals/config.json does not match temperature 0 and k=5.")
    if common.prompt_sha256() != recorded["prompt_sha256"]:
        raise SystemExit("The grounded prompt has changed since evals/config.json was written.")
    return recorded


def generate_answer(llm, question, context):
    for attempt in range(4):
        try:
            wait_for_minute(llm)
            return llm.generate_answer(question, context).strip()
        except (GeminiLimitError, GeminiAPIError, LLMResponseError) as exc:
            print(f"generation failed: {type(exc).__name__}", flush=True)
            if attempt == 3:
                raise
            time.sleep(15)
    raise SystemExit("Generation did not return an answer.")


def finished_pairs(path):
    if not path.is_file():
        return {}
    rows = common.read_csv(path)
    return {(row["question_id"], row["config"]): row for row in rows}


def main():
    dataset = common.load_dataset()
    common.require_verified(dataset)
    if not common.CONFIG_PATH.is_file():
        raise SystemExit("Missing evals/config.json.")
    from app.services.llm_service import load_env_file
    load_env_file()
    require_same_config()
    questions = [
        question
        for question in dataset["questions"]
        if not question["answerable"] and question.get("verified") is True
    ]
    if not questions:
        raise SystemExit("No verified unanswerable questions.")
    done = finished_pairs(common.UNANSWERABLE_CSV)
    remaining = [
        (question, config)
        for question in questions
        for config in CONFIGS
        if (question["id"], config) not in done
    ]
    llm = LLMService()
    require_budget(llm, len(remaining))
    papers = common.paper_by_id(dataset)
    cached = {}
    rows = list(done.values())
    for question, config in remaining:
        paper = papers[question["paper_id"]]
        if paper["paper_id"] not in cached:
            cached[paper["paper_id"]] = common.load_chunks(paper)
        chunks = cached[paper["paper_id"]]
        chunk_ids, scores = ranks_for(config, paper, chunks, question["question"])
        context = common.context_from_ids(chunks, chunk_ids)
        answer = generate_answer(llm, question["question"], context)
        rows.append(
            {
                "question_id": question["id"],
                "config": config,
                "retrieved_passages": json.dumps(
                    common.passages_with_scores(chunks, chunk_ids, scores),
                    ensure_ascii=False,
                ),
                "generated_answer": answer,
                "auto_declined": str(common.auto_declined(answer)).lower(),
                "manual_label": "",
            }
        )
        common.write_csv(common.UNANSWERABLE_CSV, FIELDS, rows)
        print(f"{question['id']} {config}", flush=True)
    print(f"Wrote {common.UNANSWERABLE_CSV} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
