"""Single validation, evaluation and logging path for all transports."""

import hashlib
import json
import time
from dataclasses import asdict
from itertools import islice

from backends.registry import get_backend
from core import profiler_service, run_store
from core.auditor import audit_disassembly, digest
from core.target_loader import (
    identifier,
    list_targets,
    load_target,
    load_workload,
    read_doc,
)
from core.trace_logger import record
from core.utilization import utilization


def _target(target_id="ame_current", doc_topic=None):
    pack = load_target(target_id)
    return dict(
        status="ok",
        targets=list_targets(),
        target_id=target_id,
        hardware_spec=pack["hardware_spec"],
        extensions=pack["isa_manifest"]["extensions"],
        doc=read_doc(target_id, doc_topic or "INDEX"),
    )


def _eval(
    task_id,
    source_path,
    workload_id,
    hypothesis,
    target_id="ame_current",
    backend="gem5",
):
    if (
        not isinstance(hypothesis, str)
        or not hypothesis.strip()
        or len(hypothesis) > 512
    ):
        raise ValueError("hypothesis must be nonempty and at most 512 characters")
    if not isinstance(source_path, str) or not source_path.strip():
        raise ValueError("source_path required")
    pack, spec = load_target(target_id), load_workload(workload_id)
    sim = get_backend(backend, pack)
    caps = sim.capabilities()
    if "summary" not in caps.trace_levels:
        return {
            "status": "unsupported",
            "reason": "backend not configured",
            "capabilities": asdict(caps),
        }
    root = run_store.new_run(task_id)
    run_store.save(root / "target.json", pack)
    run_store.save(root / "workload_spec.json", spec)
    run_store.save(root / "capabilities.json", asdict(caps))
    config = hashlib.sha256(
        json.dumps([pack, spec, backend], sort_keys=True).encode()
    ).hexdigest()
    summary = dict(
        run_id=root.name,
        target_id=target_id,
        workload_id=workload_id,
        config_sha256=config,
        backend=backend,
        status="failed",
        compiled=False,
        audit=None,
        correctness=None,
        performance=None,
        functional_path=caps.functional_path,
        profile_capabilities=caps.profile_actions,
    )
    run_store.save(root / "hypothesis.json", hypothesis)
    stage = "build"
    try:
        build = sim.build(source_path, pack, root)
        summary["compiled"] = True
        stage = "audit"
        audit_disassembly(build.disassembly, pack["isa_manifest"])
        summary["audit"] = {"pass": True, "roi_intact": True, "disasm_violations": 0}
        run_store.save(
            root / "artifacts.json",
            {
                str(p.relative_to(root)): digest(p)
                for p in (
                    build.elf_path,
                    build.disassembly,
                    *sorted((root / "source").glob("*")),
                    root / "target.json",
                    root / "workload_spec.json",
                )
            },
        )
        stage = "functional"
        check = asdict(sim.verify_functional(build.elf_path, spec))
        check["pass"] = check.pop("passed")
        summary["correctness"] = check
        if check["pass"]:
            stage = "performance"
            sim_run = sim.run_perf(build.elf_path, spec)
            metrics = sim.parse_summary_metrics(sim_run, pack)
            util = utilization(metrics, pack["hardware_spec"], spec)
            run_store.save(
                root / "metrics.json", dict(asdict(metrics), utilization=util)
            )
            baseline = next(
                (
                    r
                    for r in reversed(list(run_store.runs(task_id)))
                    if r["status"] == "ok" and run_store.comparable(summary, r)
                ),
                None,
            )
            cycles = metrics.roi_cycles
            summary.update(
                status="ok",
                performance=dict(
                    roi_cycles=cycles,
                    instructions=metrics.instructions,
                    utilization=util,
                    speedup_vs_baseline=baseline["performance"]["roi_cycles"] / cycles
                    if baseline
                    else 1,
                    wall_seconds=round(sim_run.wall_seconds, 4),
                ),
            )
    except Exception as exc:
        summary["reason"] = str(exc)[-700:]
    if summary["status"] != "ok":
        summary["failed_stage"] = stage
    run_store.save(root / "summary.json", summary)
    return summary


def _profile(task_id, request_json):
    if isinstance(request_json, str):
        request_json = json.loads(request_json)
    return profiler_service.query(task_id, request_json)


def _runs(task_id, limit=10):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be 1..100")
    rows = []
    for r in islice(run_store.runs(task_id), limit):
        p = r["performance"] or {}
        folder = run_store.task_dir(task_id) / r["run_id"]
        rows.append(
            dict(
                run_id=r["run_id"],
                status=r["status"],
                workload_id=r["workload_id"],
                roi_cycles=p.get("roi_cycles"),
                effective_compute_util=p.get("utilization", {}).get(
                    "effective_compute_util"
                ),
                hypothesis=run_store.read(folder / "hypothesis.json")[:100],
            )
        )
    return {"status": "ok", "runs": rows}


TOOLS = {
    "get_target_info": _target,
    "eval_kernel": _eval,
    "query_profile": _profile,
    "list_runs": _runs,
}


def invoke(tool, args, mode="api"):
    start = time.monotonic()
    task = "global"
    try:
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        task = identifier(args.get("task_id", "global"))
        result = TOOLS[tool](**args)
    except Exception as exc:
        result = {"status": "error", "reason": str(exc)[:500]}
    if tool == "query_profile" and isinstance(args, dict):
        req = args.get("request_json")
        if (
            isinstance(req, dict)
            and type(req.get("max_bytes")) is int
            and req["max_bytes"] >= 64
        ):
            result = profiler_service.bounded(result, 500, min(req["max_bytes"], 65536))
    record(
        task,
        mode,
        tool,
        args if isinstance(args, dict) else {},
        result,
        time.monotonic() - start,
    )
    return result


def get_target_info(target_id="ame_current", doc_topic=None):
    return invoke("get_target_info", locals())


def eval_kernel(
    task_id,
    source_path,
    workload_id,
    hypothesis=None,
    target_id="ame_current",
    backend="gem5",
):
    return invoke("eval_kernel", locals())


def query_profile(task_id, request_json):
    return invoke("query_profile", locals())


def list_runs(task_id, limit=10):
    return invoke("list_runs", locals())
