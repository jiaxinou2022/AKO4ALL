"""Single validation, evaluation and logging path for all transports."""

import fcntl
import hashlib
import json
import os
import tempfile
import time
from dataclasses import asdict
from itertools import islice
from pathlib import Path

from backends.registry import get_backend
from core import profiler_service, run_store
from core.asm_analyzer import analyze_ame
from core.auditor import audit_disassembly, audit_source, digest, snapshot
from core.precheck import check as verify_mlir
from core.target_loader import (
    ROOT,
    dependencies,
    identifier,
    list_targets,
    load_target,
    read_doc,
)
from evaluation.benchmark import gate
from evaluation.benchmark.suite import Suite, public, public_catalog
from core.target_loader import workload_target
from core.trace_logger import record
from core.utilization import utilization


def _target(target_id="ame_current", doc_topic=None, task_id="global"):
    """Read hardware and pitfalls first. Pass your task_id to log this step."""
    pack = load_target(target_id)
    return dict(
        status="ok",
        targets=list_targets(),
        contracts=public_catalog(),
        target_id=target_id,
        hardware_spec={
            k: v
            for k, v in pack["hardware_spec"].items()
            if k not in ("microarch_constraints", "TODO_CONFIRM")
        },
        microarch_constraints={
            k: v
            for k, v in pack["hardware_spec"]
            .get("microarch_constraints", {})
            .get("verified_from_config", {})
            .items()
            if k != "functional_units"
        },
        top_pitfalls=[
            line[3:]
            for line in read_doc(target_id, "pitfalls").splitlines()
            if line[:1].isdigit()
        ][:4],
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
    parent_run_id=None,
):
    """Evaluate one MLIR file or directory with a quantified hypothesis. Supply parent_run_id for edits."""
    if (
        not isinstance(hypothesis, str)
        or not hypothesis.strip()
        or len(hypothesis) > 512
    ):
        raise ValueError("hypothesis must be nonempty and at most 512 characters")
    if not isinstance(source_path, str) or not source_path.strip():
        raise ValueError("source_path required")
    suite = Suite(workload_id)
    pack, spec = workload_target(target_id, workload_id), suite.spec
    if workload_id == "rmsnorm" and backend != "gem5":
        raise ValueError("RMSNorm requires gem5")
    records = []
    sim = get_backend(backend, pack)
    caps = sim.capabilities()
    if "summary" not in caps.trace_levels:
        return {
            "status": "unsupported",
            "reason": "backend not configured",
            "capabilities": asdict(caps),
        }
    if any(
        r["workload_id"] != workload_id
        or r["target_id"] != target_id
        or r["backend"] != backend
        or r.get("suite_sha256") != suite.fingerprint
        for r in run_store.runs(task_id)
    ):
        raise ValueError(
            "task configuration or frozen suite differs, use a separate task"
        )
    root = run_store.new_run(task_id)
    run_store.save(root / "suite.json", suite.manifest())
    run_store.save(root / "target.json", pack)
    run_store.save(root / "workload_spec.json", spec)
    run_store.save(root / "capabilities.json", asdict(caps))
    config = hashlib.sha256(
        json.dumps([pack, spec, backend, suite.fingerprint], sort_keys=True).encode()
    ).hexdigest()
    summary = dict(
        run_id=root.name,
        contract=public(suite.plan),
        suite_sha256=suite.fingerprint,
        spot_checks=[],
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
    prior = [r for r in run_store.eligible(task_id) if run_store.comparable(summary, r)]
    requested = parent_run_id or os.getenv("AKO_PARENT_RUN")
    parent = (
        next((r for r in prior if r["run_id"] == requested), None)
        if requested
        else (prior[-1] if prior else None)
    )
    if requested and not parent:
        raise ValueError("invalid or unverified parent")
    if parent:
        summary["parent_run_id"] = parent["run_id"]
    stage = "build"
    try:
        if backend in ("gem5", "legacy"):
            stage = "audit_source"
            snapshot(
                source_path,
                pack,
                root / "source",
                dependencies(pack) / pack["toolchain"]["project"],
            )
            source_path = root / "source"
            stage = "precheck"
            verified = verify_mlir(source_path, pack)
            run_store.save(root / "precheck.json", verified)
            if not verified["pass"]:
                summary["precheck"] = verified
                raise ValueError(verified["errors"][0]["message"])
            stage = "audit_source"
            audit_source(source_path, pack["isa_manifest"])
            stage = "build"
            build = sim.build_prepared(root)
        else:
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
        if backend == "gem5":
            asm = analyze_ame(root / "build", build.disassembly, spec["roi"])
            run_store.save(root / "asm.json", asm)
            summary["asm_summary"] = asm["summary"]
        stage = "functional"
        check = asdict(sim.verify_functional(build.elf_path, spec))
        check["pass"] = check.pop("passed")
        summary["correctness"] = check
        if check["pass"]:
            if backend in ("gem5", "legacy"):
                gate.run_cases(
                    sim, build.elf_path, suite, suite.ids("regression"), records
                )
            stage = "performance"
            sim_run = sim.run_perf(build.elf_path, spec)
            metrics = sim.parse_summary_metrics(sim_run, pack)
            util = utilization(metrics, pack["hardware_spec"], spec)
            run_store.save(
                root / "metrics.json", dict(asdict(metrics), utilization=util)
            )
            baseline = prior[0] if prior else None
            if metrics.inst_counts:
                counts = metrics.inst_counts.copy()
                if parent:
                    prev = run_store.read(
                        run_store.task_dir(task_id) / parent["run_id"] / "metrics.json"
                    )
                    counts["delta"] = profiler_service.diff_counts(
                        prev["inst_counts"], metrics.inst_counts
                    )
                summary.update(
                    inst_counts=counts, traffic_breakdown=metrics.traffic_breakdown
                )
            cycles = metrics.roi_cycles
            if backend in ("gem5", "legacy"):
                stage = "spot_check"
                summary["spot_checks"] = gate.spot_ids(suite, prior, cycles)
                gate.run_cases(
                    sim, build.elf_path, suite, summary["spot_checks"], records
                )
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
        if (
            stage in ("functional", "spot_check")
            and records
            and not records[-1]["passed"]
        ):
            summary["correctness"] = {"pass": False, "first_error": records[-1]}
    if summary["status"] != "ok":
        summary["failed_stage"] = stage
    summary["attempt_kind"] = (
        "effective_perf_eval"
        if summary["status"] == "ok"
        else {
            "precheck": "syntax_retry"
            if "precheck" in summary
            else "verification_error",
            "build": "syntax_retry",
            "functional": "functional_fail",
            "spot_check": "functional_fail",
            "performance": "simulation_fail",
        }.get(stage, "audit_fail")
    )
    summary["budget_status"] = run_store.budget(task_id, summary["attempt_kind"])
    run_store.save(root / "summary.json", summary)
    if backend in ("gem5", "legacy"):
        if summary["status"] == "ok":
            gate.freeze_trial(root, summary, suite, records)
        elif records:
            run_store.save(root / "failed_checks.json", records)
    return summary


def _profile(task_id, request_json):
    """request_json requires action and run_id. diff_runs also requires base_run_id. Trace windows must be 1..50000 cycles."""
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
        search, validation, reason = gate.status(folder, r)
        rows.append(
            dict(
                run_id=r["run_id"],
                status=r["status"],
                validation=validation,
                trial_eligible=search,
                verification_reason=reason,
                workload_id=r["workload_id"],
                roi_cycles=p.get("roi_cycles"),
                effective_compute_util=p.get("utilization", {}).get(
                    "effective_compute_util"
                ),
                hypothesis=run_store.read(folder / "hypothesis.json")[:100],
            )
        )
    return {"status": "ok", "runs": rows}


def _precheck(task_id, source_path, target_id="ame_current"):
    """Verify MLIR locally before eval. Use a repo-relative file path."""
    rms = (
        Path(source_path).name == "rmsnorm.mlir"
        or (Path(source_path) / "rmsnorm.mlir").is_file()
    )
    data = verify_mlir(
        source_path, workload_target(target_id, "rmsnorm" if rms else None)
    )
    kind = "precheck_pass" if data["pass"] else "syntax_retry"
    return dict(
        data,
        status="ok" if data["pass"] else "failed",
        attempt_kind=kind,
        budget_status=run_store.budget(task_id, kind),
    )


def _restore(task_id, run_id, dest_path):
    """Restore accepted_best for adoption. best and trial_best are search-only. Also accepts baseline or an eligible run ID."""
    formal = run_id == "accepted_best"
    rows = list(run_store.eligible(task_id, formal))
    if run_id in ("baseline", "best", "trial_best", "accepted_best"):
        if not rows or len({r["config_sha256"] for r in rows}) != 1:
            raise ValueError("need one verified configuration")
        row = (
            rows[0]
            if run_id == "baseline"
            else min(rows, key=lambda r: r["performance"]["roi_cycles"])
        )
    else:
        row = next((r for r in rows if r["run_id"] == run_id), None)
        if not row:
            raise ValueError("unverified run")
    root = run_store.task_dir(task_id) / row["run_id"]
    pack = workload_target(row["target_id"], row["workload_id"])
    names = pack["toolchain"]["source_files"]
    dest = Path(dest_path)
    if dest.is_symlink():
        raise ValueError("symlink destination forbidden")
    dest = dest.resolve()
    if not (
        dest.is_relative_to(ROOT / "candidates")
        or dest.is_relative_to(run_store.task_dir(task_id) / "work")
    ):
        raise ValueError("restore only under candidates/ or runs/<task>/work/")
    if dest.suffix == ".mlir":
        if dest.name not in names:
            raise ValueError("undeclared kernel")
        names = [dest.name]
        dest = dest.parent
    artifacts = run_store.read(root / "artifacts.json")
    for name in names:
        if (dest / name).is_symlink() or artifacts.get("source/" + name) != digest(
            root / "source" / name
        ):
            raise ValueError("unsafe destination or modified archive")
    dest.mkdir(parents=True, exist_ok=True)
    for name in names:
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as stream:
            stream.write((root / "source" / name).read_bytes())
        Path(stream.name).replace(dest / name)
    return dict(
        status="ok",
        validation="accepted_best" if formal else "trial",
        run_id=row["run_id"],
        restored=names,
        attempt_kind="restored",
    )


TOOLS = {
    "precheck_kernel": _precheck,
    "restore_run": _restore,
    "get_target_info": _target,
    "eval_kernel": _eval,
    "query_profile": _profile,
    "list_runs": _runs,
}


def invoke(tool, args, mode="api"):
    if isinstance(args, dict) and tool in (
        "precheck_kernel",
        "eval_kernel",
        "restore_run",
    ):
        try:
            task = identifier(args.get("task_id", "global"))
        except ValueError:
            return _invoke(tool, args, mode)
        root = run_store.task_dir(task)
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".budget.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _invoke(tool, args, mode)
    return _invoke(tool, args, mode)


def _invoke(tool, args, mode):
    start = time.monotonic()
    task = "global"
    status = None
    try:
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        task = identifier(args.get("task_id", "global"))
        if tool in ("eval_kernel", "precheck_kernel"):
            status = run_store.budget(task)
            if status["consecutive_syntax_failures"] >= 5:
                raise ValueError(
                    "five consecutive syntax failures, restore best or start a new task"
                )
            if (
                tool == "eval_kernel"
                and status["effective_evals_used"] >= status["effective_evals_limit"]
            ):
                raise ValueError("effective evaluation budget exhausted")
        result = TOOLS[tool](**args)
    except Exception as exc:
        result = {"status": "error", "reason": str(exc)[:500]}
        if tool in ("eval_kernel", "precheck_kernel") and status is not None:
            result["budget_status"] = status
            result["attempt_kind"] = "rejected"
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
    if tool == "eval_kernel" and result.get("run_id") and not result.get("performance"):
        return {
            k: v
            for k, v in result.items()
            if k
            not in (
                "config_sha256",
                "functional_path",
                "profile_capabilities",
                "asm_summary",
            )
        }
    if tool == "eval_kernel" and result.get("performance"):
        # Full provenance and diagnostics remain in summary.json and trajectory.
        result = {
            k: v
            for k, v in result.items()
            if k not in ("config_sha256", "profile_capabilities", "functional_path")
        }
        contract = result["contract"]
        result["contract"] = {
            **contract,
            "rules": {
                k: v
                for k, v in contract["rules"].items()
                if k
                in ("domain", "constraints", "alias", "read_only", "in_place_buffers")
            },
        }
        result.pop("suite_sha256", None)
        p = result["performance"].copy()
        u = p["utilization"]
        p["utilization"] = {
            k: v
            for k, v in u.items()
            if k != "missing_metrics"
            and (k != "unit_active_ratio" or any(x is not None for x in v.values()))
        }
        p["utilization"]["missing_metrics"] = [
            k for k in u["missing_metrics"] if "." not in k
        ] + (
            ["unit_active_ratio"]
            if not any(x is not None for x in u["unit_active_ratio"].values())
            else []
        )
        result["performance"] = p
    return result


def precheck_kernel(task_id, source_path, target_id="ame_current"):
    return invoke("precheck_kernel", locals())


def restore_run(task_id, run_id, dest_path):
    return invoke("restore_run", locals())


def get_target_info(target_id="ame_current", doc_topic=None, task_id="global"):
    return invoke("get_target_info", locals())


def eval_kernel(
    task_id,
    source_path,
    workload_id,
    hypothesis=None,
    target_id="ame_current",
    backend="gem5",
    parent_run_id=None,
):
    return invoke("eval_kernel", locals())


def query_profile(task_id, request_json):
    return invoke("query_profile", locals())


def list_runs(task_id, limit=10):
    return invoke("list_runs", locals())
