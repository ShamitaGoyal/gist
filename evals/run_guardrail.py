"""Rerun the 30 unanswerable questions on hybrid with a score gate.

The gate is chosen from the manual labels already in evals/unanswerable_results.csv.
It is fit on those same 30 questions, so the after numbers are not a held-out estimate.

    .venv/bin/python evals/run_guardrail.py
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

import common
from app.services.grounding import INSUFFICIENT_MESSAGE, build_grounded_prompt
from app.services.llm_service import LLMService
from summarize_unanswerable import LABELS, counts


EXTRA_INSTRUCTION = "Answer only from the retrieved passages."
FIELDS = (
    "question",
    "config",
    "retrieved_passages",
    "generated_answer",
    "auto_declined",
    "manual_label",
    "score_gate",
)


def top_score(row):
    passages = json.loads(row["retrieved_passages"])
    if not passages:
        return None
    return float(passages[0]["score"])


def choose_cutoff(rows):
    """Highest hybrid score among answers you marked answered_unsupported.

    A later row is declined when its top score is less than or equal to this
    cutoff. The cutoff is computed only from these labeled rows.
    """

    unsupported = []
    for row in rows:
        if row["config"] != "hybrid":
            continue
        label = (row.get("manual_label") or "").strip()
        if label not in LABELS:
            raise SystemExit("Fill every manual_label before tuning the guardrail.")
        if label == "answered_unsupported":
            score = top_score(row)
            if score is None:
                raise SystemExit("A labeled hybrid row has no retrieval score.")
            unsupported.append(score)
    if not unsupported:
        return None
    return max(unsupported)


def guarded_prompt(question, context):
    prompt = build_grounded_prompt(question, context)
    return prompt.replace(
        "INSTRUCTIONS:\n",
        "INSTRUCTIONS:\n" + EXTRA_INSTRUCTION + "\n",
        1,
    )


def wait_for_minute(llm):
    gemini = getattr(llm, "_gemini", None)
    if gemini is None:
        return
    while gemini.usage.requests_last_minute() >= gemini.minute_limit:
        time.sleep(5)


def main():
    if not common.UNANSWERABLE_CSV.is_file():
        raise SystemExit(f"Missing {common.UNANSWERABLE_CSV}")
    dataset = common.load_dataset()
    common.require_verified(dataset)
    before_rows = common.read_csv(common.UNANSWERABLE_CSV)
    before = counts(common.UNANSWERABLE_CSV)
    cutoff = choose_cutoff(before_rows)
    questions = [question for question in dataset["questions"] if not question["answerable"]]
    llm = LLMService()
    gemini = getattr(llm, "_gemini", None)
    if gemini is not None and gemini.usage.requests_today() + len(questions) > gemini.daily_limit:
        raise SystemExit(
            "Stopping before the guardrail rerun. "
            "It would pass the local Gemini daily cap. Ollama was not used as a substitute."
        )
    papers = common.paper_by_id(dataset)
    cached = {}
    rows = []
    for question in questions:
        paper = papers[question["paper_id"]]
        if paper["paper_id"] not in cached:
            cached[paper["paper_id"]] = common.load_chunks(paper)
        chunks = cached[paper["paper_id"]]
        semantic_ids, semantic_scores = common.semantic_rank(paper, chunks, question["question"])
        keyword_ids, _keyword_scores = common.keyword_rank(chunks, question["question"])
        chunk_ids, scores = common.hybrid_rank(semantic_ids, keyword_ids)
        top = scores[0] if scores else None
        gated = cutoff is not None and (top is None or top <= cutoff)
        if gated:
            answer = INSUFFICIENT_MESSAGE
        else:
            wait_for_minute(llm)
            context = common.context_from_ids(chunks, chunk_ids)
            answer = llm.generate_text(guarded_prompt(question["question"], context)).strip()
        rows.append(
            {
                "question": question["question"],
                "config": "hybrid_guardrail",
                "retrieved_passages": json.dumps(
                    common.passages_with_scores(chunks, chunk_ids, scores),
                    ensure_ascii=False,
                ),
                "generated_answer": answer,
                "auto_declined": str(common.auto_declined(answer)).lower(),
                "manual_label": "",
                "score_gate": str(gated).lower(),
            }
        )
        print(f"{question['id']} gate={str(gated).lower()}", flush=True)
    common.write_csv(common.GUARDRAIL_CSV, FIELDS, rows)
    declined = sum(1 for row in rows if row["auto_declined"] == "true")
    report = {
        "note": (
            "The retrieval-score cutoff was tuned on these same 30 questions. "
            "The after counts are not a held-out estimate."
        ),
        "extra_instruction": EXTRA_INSTRUCTION,
        "cutoff_rule": (
            "Decline when the top hybrid reciprocal-rank score is less than or equal "
            "to the highest score among hybrid rows labeled answered_unsupported."
        ),
        "cutoff": cutoff,
        "before_manual_labels": before,
        "after_auto_declined": declined,
        "after_not_auto_declined": len(rows) - declined,
        "after_rows": len(rows),
    }
    common.GUARDRAIL_REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Wrote {common.GUARDRAIL_CSV}")


if __name__ == "__main__":
    main()
