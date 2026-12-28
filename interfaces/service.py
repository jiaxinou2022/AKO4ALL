"""Single validation, evaluation and logging path for all transports."""

import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
import time
from dataclasses import asdict
from itertools import islice
from pathlib import Path

from backends.registry import get_backend
from core import diagnostics, profiler_service, run_store
from core.knowledge import diagnostic_parser, index_store
from core.knowledge.context import TaskRetrievalContext
from backends.gem5.codegen import assembly
from evaluation.ame_codegen_probe import diagnose
from core.asm_analyzer import analyze_ame
from core.feedback import feedback, perf_shape_profile
from core.auditor import audit_disassembly, audit_source, digest, snapshot
from core.precheck import check as verify_mlir
from core.target_loader import (
    ROOT,
    dependencies,
    identifier,
    list_targets,
    load_workload,
    read_doc,
)
from evaluation.benchmark import buckets, gate
from evaluation.benchmark.suite import Suite, public, public_catalog
from core.target_loader import workload_target
from core.target_guidance import dialect_rules, retrieve, syntax_cards
from core.knowledge.schema import count_tokens
from core.trace_logger import record
from core.utilization import utilization


def survival(workload):
    tied = "msettyp mls.rm mzero.2d.m mornot.ew mprefixadd.row"
    if workload in (None, "ame_matmul"):
        tied += " | matmul only: asettyp mzero.2d.acc mmulacc.2d mmov.m.a"
    return dict(
        tied="Input 1: " + tied + ". Untied: ame.acquire ame.release mss.rm",
        rules=[
            "Share dtype, split destinations.",
            "Hoist read-only B. Keep A/out/ACC local or carry via iter_args/yield at every level.",
            "COPY may spill. Check post-RA asm.",
        ],
        examples=[
            "scf.while (%i = %z) : (i64) -> (i64)",
            'llvm.icmp "ne" %i, %n : i64',
            "%m = ame.mmov.m.a %cfg, %acc then ame.mss.rm %m, %out"
            if workload in (None, "ame_matmul")
            else "ame.mss.rm needs M",
            "llvm.getelementptr %base[%bytes] : (!llvm.ptr, i64) -> !llvm.ptr, i8",
        ],
    )


def _resolve_task(task, tool, args):
    """Pin the first complete target/workload pair under the task lock.
    Existing evaluations take precedence, including pre-upgrade tasks.
    """
    if task == "global" or tool not in (
        "get_target_info",
        "search_knowledge",
        "precheck_kernel",
        "eval_kernel",
    ):
        return args, None
    root = run_store.task_dir(task)
    path = root / "retrieval.json"
    stored = run_store.read(path) if path.exists() else None
    previous = next(run_store.runs(task), None)
    if previous:
        pack = run_store.read(root / previous["run_id"] / "target.json")
        stored = dict(
            target_id=previous["target_id"],
            workload_id=previous["workload_id"],
            profile=pack["hardware_spec"].get("soc_profile"),
        )
    if stored:
        args = dict(args)
        for key in ("target_id", "workload_id"):
            if not stored.get(key):
                continue
            if args.get(key) is not None and args[key] != stored[key]:
                raise ValueError(
                    "task configuration differs (target or workload); use a separate task"
                )
            args[key] = stored[key]
    target = args.get("target_id") or "ame_current"
    workload = args.get("workload_id")
    if target == "ra_cmodel" and not workload and tool == "search_knowledge":
        # Older clients sometimes omitted workload on the first target call.
        # Only an unambiguous, canonical name may initialise an unbound task.
        name = args.get("query")
        if isinstance(name, str) and name.strip().lower() in public_catalog():
            workload = name.strip().lower()
            args = dict(args, workload_id=workload)
    if target != "ra_cmodel":
        return args, None
    if not workload:
        return args, None if stored else dict(target_id=target)
    pack = workload_target(target, workload)
    info = dict(
        target_id=target,
        workload_id=workload,
        profile=pack["hardware_spec"].get("soc_profile"),
    )
    if stored and stored.get("workload_id") and stored != info:
        raise ValueError(
            "task configuration differs (execution profile); use a separate task"
        )
    return args, None if stored == info else info


def _search(
    query,
    kind="all",
    top_k=3,
    target_id=None,
    scope=None,
    dialect=None,
    task_id="global",
    workload_id=None,
    include_background=False,
):
    """Search Buddy syntax or scoped hardware. Pass the task_id. include_background allows explanations only."""
    target_id = target_id or "ame_current"
    context = None
    if target_id == "ra_cmodel" and workload_id:
        pack = workload_target(target_id, workload_id)
        context = TaskRetrievalContext.from_pack(pack, workload_id)
    return index_store.search_knowledge(
        query,
        kind,
        top_k,
        target=target_id,
        scope=scope,
        dialect=dialect,
        context=context,
        include_background=include_background,
    )


def search_knowledge(
    query,
    kind="all",
    top_k=3,
    target_id=None,
    scope=None,
    dialect=None,
    task_id="global",
    workload_id=None,
    include_background=False,
):
    return invoke("search_knowledge", locals())


def _target(
    target_id=None,
    doc_topic=None,
    task_id="global",
    workload_id=None,
    query=None,
    source_path=None,
    include_background=False,
):
    """Read target rules first. For ra_cmodel pass workload_id for lessons or query an operation such as scf.for."""
    target_id = target_id or "ame_current"
    pack = workload_target(target_id, workload_id)
    guidance = {}
    dialects = dialect_rules(pack, source_path, workload_id)
    if dialects:
        guidance["dialect_rules"] = dialects
    topic = doc_topic or ("soc" if "soc_profile" in pack["hardware_spec"] else "INDEX")
    scoped = target_id == "ra_cmodel" and topic == "experience" and workload_id
    if target_id == "ra_cmodel" and (query is not None or scoped or not doc_topic):
        guidance["retrieved_cards"] = retrieve(
            pack, workload_id, query=query, history=bool(scoped)
        )
    if query is not None or doc_topic:
        lookup = query or doc_topic
        if scoped and not query:
            lookup = " ".join(c["id"] for c in guidance["retrieved_cards"]) or topic
        result = _search(
            lookup,
            target_id=target_id,
            task_id=task_id,
            workload_id=workload_id,
            include_background=include_background,
        )
        if scoped and not query:
            ids = {c["id"] for c in guidance["retrieved_cards"]}
            result["matches"] = [c for c in result["matches"] if c["id"] in ids]
        guidance["knowledge"] = result
    try:
        doc = (
            read_doc(target_id, topic)
            if not scoped
            else "See retrieved_cards for this workload and profile."
        )
    except (FileNotFoundError, ValueError):
        doc = "Use knowledge.matches and suggested_terms to refine this topic."
    else:
        # A real legacy document is more useful than an unrelated spelling guess.
        if not query and guidance.get("knowledge", {}).get("mode") == "fallback":
            guidance.pop("knowledge")
    if target_id == "ame_current":
        hw = pack["hardware_spec"]
        hw["memory_hierarchy"].pop("SPM", None)
        hw["compute_units"].pop("vector", None)
    info = dict(
        status="ok",
        **(
            {"survival_card": survival(workload_id)}
            if target_id == "ame_current"
            and workload_id != "rmsnorm"
            and (not source_path or "ame" in dialects)
            else {}
        ),
        targets=list_targets(),
        contracts={
            k: v
            for k, v in public_catalog().items()
            if target_id != "ra_cmodel" or k in ("ame_matmul", "expand_tail")
        },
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
        doc=doc,
        **guidance,
    )
    if target_id == "ra_cmodel" and workload_id:
        plan = buckets.config(Suite(workload_id), "cmodel")
        if plan:
            info["shape_bucket_policy"] = plan
    if not doc_topic and not query:
        # Default context has a fixed budget. Explicit searches are separate.
        def size():
            selected = {
                k: info[k]
                for k in (
                    "dialect_rules",
                    "survival_card",
                    "retrieved_cards",
                    "top_pitfalls",
                )
                if k in info
            }
            return count_tokens(json.dumps(selected, ensure_ascii=False))

        if source_path and "ame" not in dialects and target_id == "ame_current":
            info["top_pitfalls"] = info["top_pitfalls"][1:]
        if "soc_profile" in pack["hardware_spec"] and workload_id == "ame_matmul":
            info["top_pitfalls"] = [
                info["top_pitfalls"][0],
                "Only the trusted native leaf performs packed accesses.",
            ]
        while size() > 600 and info["top_pitfalls"]:
            info["top_pitfalls"].pop()
        while size() > 600 and info.get("retrieved_cards"):
            info["retrieved_cards"].pop()
    return info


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
    bucket_plan = buckets.config(suite, backend)
    pack, spec = workload_target(target_id, workload_id), suite.spec
    cm = target_id == "ra_cmodel"
    if cm and backend != "cmodel":
        raise ValueError("ra_cmodel requires backend=cmodel")
    managed = cm or backend in ("gem5", "legacy")
    if not cm and workload_id in ("rmsnorm", "ame_matmul") and backend != "gem5":
        raise ValueError("standalone kernels require gem5")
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
        or (
            cm
            and run_store.read(
                run_store.task_dir(task_id) / r["run_id"] / "target.json"
            )
            != pack
        )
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
        if not bucket_plan or not prior:
            raise ValueError("invalid or unverified parent")
        parent = run_store.repair_parent(task_id, requested)
        if not run_store.comparable(summary, parent):
            raise ValueError("different parent configuration")
    if (
        bucket_plan
        and not prior
        and any(r["status"] == "ok" for r in run_store.runs(task_id))
    ):
        raise ValueError("no eligible baseline in existing task")
    if parent:
        summary["parent_run_id"] = parent["run_id"]
    stage = "build"
    try:
        if managed:
            stage = "audit_source"
            snapshot(
                source_path,
                pack,
                root / "source",
                dependencies(pack) / pack["toolchain"]["project"],
            )
            source_path = root / "source"
            stage = "precheck"
            verified = verify_mlir(source_path, pack, root.parent / "precheck")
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
            for field in ("symbol_addr", "symbol_addr_mod_64", "normalized_asm_hash"):
                summary[field] = asm[field]
        stage = "functional"
        check = asdict(sim.verify_functional(build.elf_path, spec))
        profile = pack["hardware_spec"].get("soc_profile")
        if check["passed"] and profile and profile["prepacked"]:
            # Force one hart past a 32-row Ztt block. With the normal 16
            # tiles on four harts an erroneous second address is never used.
            edge = 8 * profile["active_hart_limit"] + 1
            folder = root / "next_block"
            check = asdict(
                sim._simulate(
                    build.elf_path, dict(spec, shapes=[edge]), folder, 60, seed=113
                )
            )
            summary["next_block_check"] = dict(
                tiles=edge,
                passed=check["passed"],
                input_sha256=digest(folder / "input.bin"),
            )
            if not check["passed"]:
                summary["reason"] = (
                    "Ztt next-block failure: step 8 advances the tile index itself. Check per-tile byte offsets."
                )
        check["pass"] = check.pop("passed")
        summary["correctness"] = check
        if check["pass"]:
            if managed:
                gate.run_cases(
                    sim, build.elf_path, suite, suite.ids("regression"), records
                )
            if bucket_plan:
                summary["spot_checks"] = suite.ids("boundary")
                gate.run_cases(
                    sim, build.elf_path, suite, summary["spot_checks"], records
                )
            stage = "performance"
            sim_run = sim.run_perf(build.elf_path, spec)
            metrics = sim.parse_summary_metrics(sim_run, pack)
            if metrics.stalls is not None:
                summary["profile_capabilities"] = sorted(
                    set(caps.profile_actions) | {"get_stall_breakdown"}
                )
                caps.available_metrics.update({k: True for k in metrics.stalls})
                caps.available_metrics.update(
                    stalls=True,
                    ame_overlap_cycles=True
                    if metrics.overlap_cycles is not None
                    else None,
                    active_cycles=True,
                    overlap_cycles=True if metrics.overlap_cycles is not None else None,
                )
                run_store.save(
                    root / "capabilities.json",
                    dict(asdict(caps), profile_actions=summary["profile_capabilities"]),
                )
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
            if bucket_plan:
                gate_result = buckets.evaluate(
                    bucket_plan, sim, build.elf_path, suite, parent, prior
                )
            if managed and not bucket_plan:
                stage = "spot_check"
                summary["spot_checks"] = gate.spot_ids(suite, prior, cycles)
                gate.run_cases(
                    sim, build.elf_path, suite, summary["spot_checks"], records
                )
            summary.update(
                status="ok",
                performance=dict(
                    **(
                        dict(
                            model_steps=cycles,
                            timing_unit="model_steps",
                            scope="boot_to_idle",
                        )
                        if cm
                        else {}
                    ),
                    roi_cycles=cycles,
                    instructions=metrics.instructions,
                    utilization=util,
                    speedup_vs_baseline=baseline["performance"]["roi_cycles"] / cycles
                    if baseline
                    else 1,
                    wall_seconds=round(sim_run.wall_seconds, 4),
                ),
            )
            if "soc" in metrics.memory:
                summary["soc_counters"] = metrics.memory["soc"]
            if parent:
                summary.update(feedback(summary, prior, parent, pack["hardware_spec"]))
            else:
                shape = summary["workload_profile"] = perf_shape_profile(suite)
                if "soc" in metrics.memory and workload_id == "ame_matmul":
                    from backends.cmodel.soc.backend import partition

                    limit = pack["hardware_spec"]["soc_profile"]["active_hart_limit"]
                    shape["tiles_by_hart"] = [
                        hi - lo for lo, hi in partition(shape["tiles"], limit)
                    ]
            summary.update(
                profiler_service.comparison(
                    root, summary, asdict(metrics), parent, baseline
                )
            )
            if bucket_plan:
                summary.update(gate_result)
                if gate_result["gate_status"] == "rejected_by_guard_bucket":
                    summary.pop("restore_target", None)
            if summary.get("diagnostic", {}).get("kind") == "perf_regression":
                summary.update(
                    decision_hint="regressed_consider_restore",
                    restore_target=parent["run_id"],
                    suggestion=summary["diagnostic"]["next_action"],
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
            "build": "verification_error",
            "functional": "functional_fail",
            "spot_check": "functional_fail",
            "performance": "simulation_fail",
        }.get(stage, "audit_fail")
    )
    if summary["status"] != "ok":
        diagnostic = diagnostics.failure(root, summary)
        if diagnostic:
            if stage == "precheck":
                diagnostic["injected_cards"] = syntax_cards(
                    pack, workload_id, summary.get("precheck", {})
                )
            summary["diagnostic"] = diagnostic
            if diagnostic["kind"] == "ame_register_transfer":
                summary["attempt_kind"] = "ame_register_transfer"
                summary["source_sha256"] = run_store.read(root / "precheck.json")[
                    "source_sha256"
                ]
                diagnostics.streak(task_id, diagnostic, summary["source_sha256"])
    summary["budget_status"] = run_store.budget(task_id, summary["attempt_kind"])
    run_store.save(root / "summary.json", summary)
    if managed:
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
                **{k: r[k] for k in ("gate_status", "promoted_to_best") if k in r},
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


def _precheck(
    task_id,
    source_path,
    target_id="ame_current",
    codegen=True,
    workload_id=None,
    parent_run_id=None,
):
    """Verify MLIR and audit source. Optional post-RA warnings never run a simulation."""
    if type(codegen) is not bool:
        raise ValueError("codegen must be boolean")
    path = Path(source_path).resolve(strict=True)
    workload = workload_id or next(
        (
            w
            for f, w in [("matmul.mlir", "ame_matmul"), ("rmsnorm.mlir", "rmsnorm")]
            if path.name == f or (path / f).is_file()
        ),
        None,
    )
    if not workload and path.name == "expand_to_fused.mlir":
        workload = "expand_tail"
    pack = workload_target(target_id, workload)
    task = run_store.task_dir(task_id)
    manifest = pack["isa_manifest"]
    names = pack["toolchain"]["source_files"] if path.is_dir() else [path.name]
    parent = (
        parent_run_id
        or os.getenv("AKO_PARENT_RUN")
        or next(
            (r["run_id"] for r in run_store.runs(task_id) if r["status"] == "ok"), None
        )
    )
    if parent:
        identifier(parent)
    if any(name not in pack["toolchain"]["source_files"] for name in names):
        raise ValueError("expected declared MLIR file or complete candidate directory")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name in names:
            (folder / name).write_bytes(
                ((path / name) if path.is_dir() else path).read_bytes()
            )
        data = verify_mlir(
            folder if path.is_dir() else folder / path.name, pack, task / "precheck"
        )
        kind = "precheck_pass"
        if not data["pass"]:
            kind = "syntax_retry"
            data["diagnostic"] = dict(
                kind="mlir_syntax",
                failed_stage=data["stage"],
                injected_cards=syntax_cards(pack, workload, data),
            )
        else:
            try:
                audit_source(
                    folder,
                    dict(manifest, inputs={n: manifest["inputs"][n] for n in names}),
                )
            except ValueError as exc:
                kind = "audit_fail"
                data["pass"] = False
                data.update(
                    stage="audit_source",
                    reason=str(exc),
                    diagnostic=diagnostics.source_error(str(exc), parent),
                )
            if data["pass"] and codegen and target_id == "ra_cmodel":
                try:
                    root = folder / "preflight"
                    root.mkdir()
                    build = get_backend("cmodel", pack).build(folder, pack, root)
                    audit_disassembly(build.disassembly, manifest)
                    data["codegen"] = {"pass": True}
                except Exception as exc:
                    kind = "audit_fail"
                    log = root / "build.log"
                    stderr = (
                        log.read_text(errors="replace") if log.is_file() else str(exc)
                    )
                    if diagnostic_parser.LOCATION.search(stderr):
                        parsed = diagnostic_parser.parse(
                            stderr, (folder / names[0]).read_text()
                        )
                        data["compiler_error"] = dict(
                            line=parsed["line"],
                            col=parsed["col"],
                            **diagnostic_parser.feedback(parsed, target_id),
                        )
                    data.update(
                        {"pass": False, "stage": "codegen", "reason": str(exc)[-500:]}
                    )
            if (
                data["pass"]
                and codegen
                and target_id == "ame_current"
                and workload != "rmsnorm"
            ):
                start = time.perf_counter()
                cached = []
                findings = []
                try:
                    for name in names:
                        src = folder / name
                        raw, hit = assembly(src, pack, task, generate=True)
                        if hit:
                            cached.append(name)
                        findings.extend(
                            diagnose(src.read_text(), raw.decode(), manifest)
                        )
                    data["codegen_probe"] = dict(
                        status="warning" if findings else "no_match",
                        cache_hit=len(cached) == len(names),
                    )
                    run_store.save(
                        task / "last_probe.json",
                        dict(
                            cache_hit=len(cached) == len(names),
                            elapsed_ms=round(1000 * (time.perf_counter() - start), 2),
                            source_sha256=data["source_sha256"],
                        ),
                    )
                except (OSError, subprocess.SubprocessError) as exc:
                    stderr = getattr(exc, "stderr", None) or str(exc)
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode(errors="replace")
                    if diagnostic_parser.LOCATION.search(stderr):
                        parsed = diagnostic_parser.parse(stderr, src.read_text())
                        data["compiler_error"] = dict(
                            line=parsed["line"],
                            col=parsed["col"],
                            **diagnostic_parser.feedback(parsed, target_id),
                        )
                    data["codegen_probe"] = dict(status="error", reason=str(exc)[:300])
                if findings:
                    kind = "codegen_warning"
                    note = (
                        diagnostics.path_note(workload, load_workload(workload))
                        if workload
                        else None
                    )
                    diagnostic = diagnostics.transfer(
                        findings[0],
                        "precheck_codegen",
                        "Restricted paired register transfers in post-RA assembly",
                        parent,
                        note=note,
                    )
                    diagnostics.streak(task_id, diagnostic, data["source_sha256"])
                    data["diagnostic"] = diagnostic
    return dict(
        data,
        status="ok" if data["pass"] else "failed",
        attempt_kind=kind,
        budget_status=run_store.budget(task_id, kind),
    )


def _restore(task_id, run_id, dest_path):
    """Restore accepted_best for adoption. A guard rejection is editable only by explicit run ID."""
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
            row = run_store.repair_parent(task_id, run_id)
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
        validation="accepted_best"
        if formal
        else "repair_only"
        if row.get("gate_status") == "rejected_by_guard_bucket"
        else "trial",
        run_id=row["run_id"],
        restored=names,
        attempt_kind="restored",
    )


TOOLS = {
    "search_knowledge": _search,
    "precheck_kernel": _precheck,
    "restore_run": _restore,
    "get_target_info": _target,
    "eval_kernel": _eval,
    "query_profile": _profile,
    "list_runs": _runs,
}


def invoke(tool, args, mode="api"):
    if isinstance(args, dict) and tool in (
        "get_target_info",
        "search_knowledge",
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
        args, binding = _resolve_task(task, tool, args)
        result = TOOLS[tool](**args)
        if binding and result.get("status") != "error":
            run_store.save(run_store.task_dir(task) / "retrieval.json", binding)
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
            if k
            not in (
                "config_sha256",
                "profile_capabilities",
                "functional_path",
                "symbol_addr",
                "symbol_addr_mod_64",
                "normalized_asm_hash",
                "spot_checks",
                "attempt_kind",
                "parent_run_id",
            )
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
        if "inst_counts" in result:
            result["inst_counts"] = {
                k: v for k, v in result["inst_counts"].items() if k != "delta"
            }
        p = result["performance"].copy()
        u = p["utilization"]
        p["utilization"] = {
            k: v
            for k, v in u.items()
            if k != "missing_metrics"
            and (k != "unit_active_ratio" or any(x is not None for x in v.values()))
        }
        if "unit_active_ratio" in p["utilization"]:
            p["utilization"]["unit_active_ratio"] = {
                k: v for k, v in u["unit_active_ratio"].items() if v is not None
            }
        p["utilization"].pop("roofline_basis", None)
        # Numeric counter values and all full precision fields stay in metrics.json.
        result["asm_summary"] = {
            k: v
            for k, v in result.get("asm_summary", {}).items()
            if k in ("code_size_bytes", "stack_frame_bytes", "spills", "reloads")
        }
        result["correctness"] = {"pass": result["correctness"]["pass"]}
        if "vs_parent" in result:
            # Repeat the public contract for each edit. Keep bulky utilization
            # prose in the archive when comparisons already explain the change.
            p["utilization"].pop("bottleneck_hint", None)
        if "causal_counters" in result and result.get("backend") == "gem5":
            # Keep the counters that are not already in the parent comparison.
            result["inst_counts"] = {
                k: v
                for k, v in result.get("inst_counts", {}).items()
                if k in ("IntDiv", "IntMult", "committed_insts")
            }
            result["traffic_breakdown"] = {
                k: v
                for k, v in result.get("traffic_breakdown", {}).items()
                if k
                in (
                    "ifetch_bytes",
                    "data_read_bytes",
                    "data_write_bytes",
                    "total_dram_bytes",
                )
            }
            p["utilization"].pop("bottleneck_hint", None)
            p["utilization"].pop("unit_active_ratio", None)
            if "vs_parent" in result:
                result["vs_parent"] = {
                    k: v
                    for k, v in result["vs_parent"].items()
                    if k
                    in (
                        "parent_run_id",
                        "cycles_delta",
                        "asm_changed",
                        "stack_reload_delta",
                        "code_size_bytes_delta",
                    )
                }
            elif "workload_profile" in result:
                result["workload_profile"] = dict(result["workload_profile"])
                result["workload_profile"].pop("contract_domain_reminder", None)
        result["performance"] = p
        # Preserve the domain, comparisons and budget on longer task responses.
        for obj, key in (
            (result["contract"], "operator"),
            (result, "target_id"),
            (result, "backend"),
        ):
            if (
                len(json.dumps(result).encode()) <= 2450
                and len(json.dumps(result, separators=(",", ":")).encode()) < 2048
            ):
                break
            obj.pop(key, None)
    return result


def precheck_kernel(
    task_id,
    source_path,
    target_id="ame_current",
    codegen=True,
    workload_id=None,
    parent_run_id=None,
):
    return invoke("precheck_kernel", locals())


def restore_run(task_id, run_id, dest_path):
    return invoke("restore_run", locals())


def get_target_info(
    target_id=None,
    doc_topic=None,
    task_id="global",
    workload_id=None,
    query=None,
    source_path=None,
    include_background=False,
):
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
