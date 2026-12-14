"""Count manual labels in evals/unanswerable_results.csv.

    .venv/bin/python evals/summarize_unanswerable.py

Blank labels are counted as unlabeled. This script does not change the file.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common


LABELS = ("declined", "answered_supported", "answered_unsupported")


def counts(path):
    rows = common.read_csv(path)
    by_config = {}
    for row in rows:
        config = row["config"]
        label = (row.get("manual_label") or "").strip()
        bucket = by_config.setdefault(
            config,
            {name: 0 for name in (*LABELS, "unlabeled", "invalid")},
        )
        if not label:
            bucket["unlabeled"] += 1
        elif label in LABELS:
            bucket[label] += 1
        else:
            bucket["invalid"] += 1
    return by_config


def print_counts(by_config):
    if not by_config:
        print("No rows.")
        return
    header = ("config", *LABELS, "unlabeled", "invalid")
    print(" ".join(f"{name:<22}" for name in header))
    for config in sorted(by_config):
        bucket = by_config[config]
        values = [config, *(str(bucket[name]) for name in (*LABELS, "unlabeled", "invalid"))]
        print(" ".join(f"{value:<22}" for value in values))


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else common.UNANSWERABLE_CSV
    if not path.is_file():
        raise SystemExit(f"Missing {path}")
    print_counts(counts(path))


if __name__ == "__main__":
    main()
