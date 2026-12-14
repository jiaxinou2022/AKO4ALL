import difflib
import fcntl
import json
import os
from datetime import datetime, timezone

from core.run_store import runs, task_dir


def changes(folder, previous):
    added = removed = 0
    for file in folder.glob("*"):
        old = previous / file.name if previous else None
        before = old.read_text().splitlines() if old and old.exists() else []
        for line in difflib.unified_diff(before, file.read_text().splitlines()):
            added += line.startswith("+") and not line.startswith("+++")
            removed += line.startswith("-") and not line.startswith("---")
    return {"added": added, "removed": removed}


def record(task, mode, tool, args, result, duration):
    root = task_dir(task)
    root.mkdir(parents=True, exist_ok=True)
    row = dict(
        timestamp=datetime.now(timezone.utc).isoformat(),
        client=os.getenv("AKO_CLIENT", "local"),
        model=os.getenv("AKO_MODEL", "unspecified"),
        interface_mode=mode,
        origin=os.getenv("AKO_ORIGIN", "unspecified"),
        group=os.getenv("AKO_GROUP"),
        round=os.getenv("AKO_ROUND"),
        parent_run_id=os.getenv("AKO_PARENT_RUN"),
        tool=tool,
        arguments=args,
        hypothesis=args.get("hypothesis"),
        status=result["status"],
        elapsed_s=round(duration, 4),
        run_id=result.get("run_id")
        or (
            args["request_json"].get("run_id")
            if isinstance(args.get("request_json"), dict)
            and isinstance(args["request_json"].get("run_id"), str)
            else None
        ),
        code_diff=None,
        metrics_delta=None,
    )
    if not isinstance(row["hypothesis"], str):
        row["hypothesis"] = None
    if tool == "eval_kernel" and result.get("run_id"):
        row["summary"] = result
        prev = next(
            (
                r
                for r in runs(task)
                if r["run_id"] < row["run_id"]
                and (not row["parent_run_id"] or r["run_id"] == row["parent_run_id"])
                and r["config_sha256"] == result["config_sha256"]
                and r["status"] == "ok"
            ),
            None,
        )
        row["code_diff"] = changes(
            root / row["run_id"] / "source",
            root / prev["run_id"] / "source" if prev else None,
        )
        if prev and result["status"] == "ok":
            p, q = result["performance"], prev["performance"]
            row["metrics_delta"] = {
                k: p[k] - q[k] for k in ("roi_cycles", "instructions")
            }
            for k in ("effective_compute_util", "mem_bw_util", "roofline_efficiency"):
                a, b = p["utilization"][k], q["utilization"][k]
                row["metrics_delta"][k] = a - b if None not in (a, b) else None
    if tool == "query_profile":
        row["response"] = result
    with (root / "trajectory.jsonl").open("a+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        row["step"] = sum(1 for _ in stream) + 1
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()
