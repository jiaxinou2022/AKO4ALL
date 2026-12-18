import json

from backends.base import SimRunResult
from backends.registry import get_backend
from core.asm_analyzer import asm_diff
from core.auditor import digest
from core.run_store import comparable, read, successful
from core.target_loader import workload_target
from evaluation.benchmark.suite import Suite

ACTIONS = {
    "get_isa_mix",
    "get_memory_hierarchy",
    "get_stall_breakdown",
    "get_hotspot_pcs",
    "get_pipeline_window",
    "diff_runs",
}


def bounded(result, top, budget):
    if "items" in result and len(result["items"]) > top:
        result["items"] = result["items"][:top]
        result["truncated"] = True
    while len(json.dumps(result, ensure_ascii=False).encode()) > budget:
        result["truncated"] = True
        if result.get("items"):
            result["items"].pop()
        elif (result.get("asm_diff") or {}).get("new_stack_reloads_top_k"):
            result["asm_diff"]["new_stack_reloads_top_k"].pop()
        elif "delta" in result and "cycles_delta" in result:
            result.pop("delta")
        else:
            return {"status": result["status"], "truncated": True}
    return result


def diff_counts(a, b):
    return {
        k: b[k] - a[k] if a.get(k) is not None and b.get(k) is not None else None
        for k in sorted(a.keys() | b.keys())
    }


def diff(a, b):
    def delta(x, y):
        if isinstance(x, dict) and isinstance(y, dict):
            return {
                k: delta(x.get(k), y.get(k))
                for k in sorted(x.keys() | y.keys())
                if k
                not in (
                    "bound_type",
                    "missing_metrics",
                    "roofline_basis",
                    "bottleneck_hint",
                )
            }
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            return y - x
        return None

    return {
        k: delta(a[k], b[k])
        for k in (
            "roi_cycles",
            "instructions",
            "utilization",
            "isa_mix",
            "stalls",
            "memory",
        )
    }


def query(task_id, request_json):
    req = request_json
    if not isinstance(req, dict) or req.get("action") not in ACTIONS:
        raise ValueError("invalid profile action")
    action = req["action"]
    if set(req) - {
        "action",
        "run_id",
        "base_run_id",
        "top_k",
        "max_bytes",
        "roi",
        "start_cycle",
        "cycles",
        "auto_reprofile_if_missing",
    }:
        raise ValueError("unknown profile option")
    for key, low, high in (
        ("top_k", 1, 500),
        ("max_bytes", 64, 65536),
        ("cycles", 1, 50000),
        ("start_cycle", 0, 10**12),
    ):
        if key in req and (type(req[key]) is not int or not low <= req[key] <= high):
            raise ValueError(f"{key} must be an integer in [{low}, {high}]")
    if type(req.get("auto_reprofile_if_missing", False)) is not bool:
        raise ValueError("auto_reprofile_if_missing must be boolean")
    root, summary, data = successful(task_id, req.get("run_id"))
    pack = read(root / "target.json")
    backend = get_backend(summary["backend"], pack)
    actions = backend.capabilities().profile_actions
    result = {"status": "ok"}
    if action not in actions:
        result = {
            "status": "unsupported",
            "reason": "backend lacks this counter or trace",
            "supported_actions": actions,
        }
    elif action == "diff_runs":
        base_root, base, previous = successful(task_id, req.get("base_run_id"))
        if not comparable(base, summary):
            raise ValueError("cannot compare different configurations")
        change = result["delta"] = diff(previous, data)

        def asm(folder):
            path = folder / "asm.json"
            return read(path) if path.exists() else None

        result.update(
            cycles_delta=change["roi_cycles"],
            pct_change=100 * change["roi_cycles"] / previous["roi_cycles"],
            inst_counts_delta=diff_counts(
                previous.get("inst_counts", {}), data.get("inst_counts", {})
            ),
            traffic_delta=diff_counts(
                previous.get("traffic_breakdown", {}), data.get("traffic_breakdown", {})
            ),
            asm_diff=asm_diff(asm(base_root), asm(root), req.get("top_k", 5)),
        )
    elif action in ("get_hotspot_pcs", "get_pipeline_window"):
        if pack != workload_target(summary["target_id"], summary["workload_id"]) or (
            read(root / "workload_spec.json") != Suite(summary["workload_id"]).spec
        ):
            raise ValueError("target or workload changed since evaluation")
        for path, expected in read(root / "artifacts.json").items():
            if digest(root / path) != expected:
                raise ValueError("archived artifact changed")
        result = backend.parse_detailed_trace(SimRunResult(root / "perf", 0), req, pack)
    else:
        key = {
            "get_isa_mix": "isa_mix",
            "get_memory_hierarchy": "memory",
            "get_stall_breakdown": "stalls",
        }[action]
        if data[key] is None:
            result = {
                "status": "unsupported",
                "reason": "missing counters",
                "supported_actions": [a for a in actions if a != action],
            }
        else:
            result["items"] = [
                {"name": k, "value": v}
                for k, v in sorted(
                    data[key].items(),
                    key=lambda item: item[1] if item[1] is not None else -1,
                    reverse=True,
                )
            ]
    return bounded(result, req.get("top_k", 20), req.get("max_bytes", 8192))
