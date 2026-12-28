"""Summarize RA traces without copying source, private data or free-form tool output."""

import argparse
import json
from collections import Counter
from pathlib import Path

from core.run_store import read, save, task_dir
from evaluation.benchmark.gate import status


def issue(row):
    response = row.get("response", {})
    errors = response.get("errors") or []
    msg = str(errors[0].get("message", "") if errors else response.get("reason", ""))
    if "scf_idioms.md" in msg:
        return "missing_scf_topic"
    if errors:
        snippet = " ".join(errors[0].get("snippet_3lines", []))
        if "iter_args" in snippet and "expected" in msg:
            return "iter_args_syntax"
        if "scf.for" in snippet and "expects different" in msg:
            return "induction_type"
        if "scf.while" in snippet:
            return "while_signature"
        if "arith.cmpi" in snippet and "expected ','" in msg:
            return "cmpi_comma"
    for needle, label in (
        ("alignment", "alignment"),
        ("scf.while", "while_signature"),
        ("vector.splat", "vector_splat"),
        ("dense<", "literal_table"),
        ("disallowed instruction", "isa_policy"),
    ):
        if needle in msg:
            return label
    return row.get("attempt_kind") or "other"


def summarize(task):
    root = task_dir(task)
    events = [
        json.loads(s) for s in (root / "trajectory.jsonl").read_text().splitlines()
    ]
    failures = Counter()
    calls = Counter()
    trials = []
    for event in events:
        tool = event["tool"]
        calls[tool] += 1
        if event["status"] != "ok":
            failures[issue(event)] += 1
        if tool != "eval_kernel" or "summary" not in event:
            continue
        run = event["run_id"]
        folder = root / run
        row = read(folder / "summary.json")
        if row["target_id"] != "ra_cmodel" or row != event["summary"]:
            raise ValueError("expected an unchanged RA evaluation")
        _, verdict, reason = status(folder, row)
        item = dict(
            run=run,
            parent=row.get("parent_run_id"),
            workload=row["workload_id"],
            config=row["config_sha256"],
            verdict=verdict,
            outcome=reason if row["status"] == "ok" else row["failed_stage"],
        )
        if row.get("performance"):
            item.update(
                model_steps=row["performance"]["model_steps"],
                retired=row["performance"]["instructions"],
            )
        elif row.get("failed_stage") == "functional":
            item["first_byte"] = (
                (row.get("correctness") or {}).get("first_error") or {}
            ).get("byte_offset")
        if row.get("soc_counters"):
            counters = row["soc_counters"]
            harts = counters["harts"]
            item.update(
                awake=[h["ppmu_awake"] for h in harts],
                rvv=sum(h["rvv"] for h in harts),
                mma=sum(h["ztt_mma"] for h in harts),
                spm=counters["spm_transport"],
            )
        trials.append(item)
    if len({x["config"] for x in trials}) != 1:
        raise ValueError("need one configuration per task")
    return dict(
        task=task, tool_calls=dict(calls), failures=dict(failures), trials=trials
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    save(args.out, [summarize(task) for task in args.tasks])
