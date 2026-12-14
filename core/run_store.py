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
