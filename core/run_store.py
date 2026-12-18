import json
import os
from datetime import datetime, timezone
from uuid import uuid4

from core.target_loader import ROOT, identifier


def task_dir(task):
    return (ROOT / os.getenv("AKO_RUNS", "runs") / identifier(task)).resolve()


def new_run(task):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    path = task_dir(task) / (stamp + "-" + uuid4().hex[:8])
    path.mkdir(parents=True)
    return path


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    temp.replace(path)


def read(path):
    return json.loads(path.read_text())


def runs(task):
    for path in sorted(task_dir(task).glob("*/summary.json"), reverse=True):
        yield read(path)


def successful(task, run_id):
    root = task_dir(task) / identifier(run_id)
    summary = read(root / "summary.json")
    if summary["status"] != "ok":
        raise ValueError("run has no verified performance")
    return root, summary, read(root / "metrics.json")


def comparable(a, b):
    return all(
        a[k] == b[k] for k in ("target_id", "workload_id", "backend", "config_sha256")
    )


def budget(task, kind=None):
    path = task_dir(task) / "trajectory.jsonl"
    kinds = []
    if path.exists():
        with path.open() as stream:
            for line in stream:
                row = json.loads(line)
                previous = row.get("attempt_kind")
                if (
                    not previous
                    and row["tool"] == "eval_kernel"
                    and row.get("status") == "ok"
                ):
                    previous = "effective_perf_eval"
                kinds.append(previous)
    kinds.append(kind)
    consecutive = 0
    for k in reversed(kinds):
        if k == "syntax_retry":
            consecutive += 1
        elif k in (
            "effective_perf_eval",
            "functional_fail",
            "precheck_pass",
            "audit_fail",
            "simulation_fail",
            "restored",
        ):
            break
    return dict(
        effective_evals_used=kinds.count("effective_perf_eval"),
        effective_evals_limit=int(os.getenv("AKO_EFFECTIVE_EVALS_LIMIT", "8")),
        syntax_retries_used=kinds.count("syntax_retry"),
        consecutive_syntax_failures=consecutive,
    )


def boundary_failure(root):
    record = root / "boundary.json"
    return record.exists() and not read(record)["passed"]


def eligible(task):
    for row in reversed(list(runs(task))):
        if (
            row["status"] != "ok"
            or not (row.get("audit") or {}).get("pass")
            or not (row.get("correctness") or {}).get("pass")
        ):
            continue
        verdict = task_dir(task) / row["run_id"] / "acceptance.json"
        if not boundary_failure(verdict.parent) and (
            not verdict.exists() or read(verdict)["passed"]
        ):
            yield row
