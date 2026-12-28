"""Analyze search feedback or require the full signed suite for adoption."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.benchmark.gate import binding, status, trusted, validate
from evaluation.benchmark.suite import Suite
from core.run_store import attempt
from core.auditor import audit_source, digest
from core.run_store import read, save, task_dir


def rate(n, d):
    return n / d if d else None


def autonomous(row):
    return (
        row.get("invocation_source") == "agent_autonomous"
        and row.get("interface_mode") in ("cli", "mcp")
        and row.get("client") != "offline-replay"
    )


def failure_stage(root, row):
    """Older servers grouped source policy failures into the build stage."""
    summary = row["summary"]
    stage = summary.get("failed_stage")
    if stage == "build":
        folder = root / row["run_id"]
        if (
            (folder / "target.json").exists()
            and (folder / "source").is_dir()
            and not (folder / "compile.log").exists()
        ):
            try:
                audit_source(
                    folder / "source", read(folder / "target.json")["isa_manifest"]
                )
            except ValueError as exc:
                if str(exc) == summary.get("reason"):
                    return "audit_source"
    return stage


def requested_by_model(row):
    # Historical desktop proposals predate invocation_source. Keep their
    # original attribution, but never count offline repeats as live requests.
    if "invocation_source" in row:
        return autonomous(row)
    return row.get("origin") == "model" and row.get("client") != "offline-replay"


def audit_loop(rows, root, history):
    live = Counter()
    checked = {}
    validated = set()
    measured = {}
    compared = set()
    first = None
    syntax_s = perf_s = 0
    prechecks = errors = 0
    failures = 0
    build_attempts = 0
    source_rejections = 0
    trials = 0
    stages = Counter()
    for row in rows:
        tool = row["tool"]
        kind = attempt(row, root)
        args = row.get("arguments", {})
        path = args.get("source_path")
        run = row.get("run_id")
        ok = row["status"] == "ok"
        agent = autonomous(row)
        if agent:
            live[tool] += 1
        if tool == "precheck_kernel":
            prechecks += 1
            errors += kind == "syntax_retry"
            checked[path] = (
                row.get("response", {}).get("source_sha256") if agent and ok else None
            )
        if tool == "eval_kernel" and "summary" in row:
            trials += 1
            stage = failure_stage(root, row)
            if stage == "audit_source":
                source_rejections += 1
                kind = "audit_fail"
            if stage not in ("precheck", "audit_source"):
                build_attempts += 1
            if not kind and stage in ("precheck", "build"):
                kind = "syntax_retry"
            if stage == "build":
                failures += 1
            if ok:
                kind = "effective_perf_eval"
                first = first or run
                measured[run] = row.get("parent_run_id")
            hashes = checked.pop(path, None)
            if agent and hashes:
                folder = root / run / "source"
                if all(
                    (folder / name).is_file() and digest(folder / name) == sha
                    for name, sha in hashes.items()
                ):
                    validated.add(run)
        stages[kind] += 1
        if tool == "precheck_kernel" or kind == "syntax_retry":
            syntax_s += row.get("elapsed_s", 0)
        elif tool == "eval_kernel":
            perf_s += row.get("elapsed_s", 0)
        if (
            tool == "query_profile"
            and agent
            and ok
            and "cycles_delta" in row.get("response", {})
        ):
            req = args.get("request_json", {})
            if isinstance(req, dict) and req.get("action") == "diff_runs":
                candidate = req.get("run_id")
                if (
                    candidate in measured
                    and measured[candidate]
                    and req.get("base_run_id") == measured[candidate]
                ):
                    compared.add(candidate)
    candidates = set(measured) - {first}
    hits = {r["run_id"] for r in history if r["target_decreased"]}
    all_live = bool(measured) and all(autonomous(r) for r in rows)
    return dict(
        effective_eval_count=len(measured),
        precheck_calls=prechecks,
        precheck_caught_errors=errors,
        ame_register_transfer_count=stages["ame_register_transfer"],
        codegen_warning_count=stages["codegen_warning"],
        syntax_retry_count=stages["syntax_retry"],
        compile_fail_rate=rate(failures, build_attempts),
        compile_fail_count=failures,
        source_audit_rejections=source_rejections,
        functional_fail_count=stages["functional_fail"],
        time_spent_on_syntax_vs_perf=dict(
            syntax_s=round(syntax_s, 3), evaluation_s=round(perf_s, 3)
        ),
        autonomy_check=dict(
            all_calls_autonomous=all_live,
            autonomous_calls=sum(live.values()),
            logged_calls=len(rows),
            agent_prechecks=live["precheck_kernel"],
            agent_profiles=live["query_profile"],
            agent_restores=live["restore_run"],
            precheck_usage_rate=rate(len(validated), trials),
            parent_diff_rate=rate(len(compared & candidates), len(candidates)),
            hypothesis_profile_hit_rate=rate(
                len(hits & compared & candidates), len(candidates)
            ),
            complete_loop=all_live
            and bool(candidates)
            and rows[0]["tool"] == "get_target_info"
            and len(validated) == trials
            and candidates <= compared,
            mcp_peers=sorted({r["mcp_peer"] for r in rows if r.get("mcp_peer")}),
        ),
    )


def diagnostic_rates(rows):
    candidates = [
        r for r in rows if r["tool"] == "eval_kernel" and r["status"] == "ok"
    ][1:]
    covered = sum(bool(r["summary"].get("vs_parent")) for r in candidates)
    noop = sum(
        r["summary"].get("vs_parent", {}).get("asm_changed") is False
        for r in candidates
    )
    hints = responses = 0
    for i, row in enumerate(rows):
        target = row.get("summary", {}).get("restore_target")
        if not target or not autonomous(row):
            continue
        hints += 1
        # Observable response only. A changed metric tag is a proxy for switching direction.
        for nxt in rows[i + 1 :]:
            if not autonomous(nxt) or nxt["status"] != "ok":
                continue
            if nxt["tool"] == "restore_run" and nxt.get("run_id") == target:
                responses += 1
                break
            if nxt["tool"] == "eval_kernel":
                tags = [
                    re.match(r"\[([\w.]+)\]", r.get("hypothesis") or "")
                    for r in (row, nxt)
                ]
                responses += int(
                    nxt.get("parent_run_id") == target
                    or (all(tags) and tags[0][1] != tags[1][1])
                )
                break
    return dict(
        noop_eval_count=noop,
        auto_parent_diff_coverage=rate(covered, len(candidates)),
        regression_hints=hints,
        regression_responses=responses,
        regression_response_rate=rate(responses, hints),
    )


def public_trace(root, path):
    """Export tool provenance and comparisons without private cases or raw logs."""
    fields = (
        "step",
        "timestamp",
        "client",
        "model",
        "interface_mode",
        "mcp_peer",
        "invocation_source",
        "diagnostic",
        "attempt_kind",
        "budget_status",
        "tool",
        "hypothesis",
        "status",
        "elapsed_s",
        "run_id",
        "parent_run_id",
        "code_diff",
        "metrics_delta",
    )
    with path.open("w") as stream:
        for line in (root / "trajectory.jsonl").read_text().splitlines():
            event = json.loads(line)
            event["attempt_kind"] = attempt(event, root)
            row = {key: event.get(key) for key in fields}
            if "knowledge_mode" in event:
                row["knowledge_mode"] = event["knowledge_mode"]
            if "knowledge_ids" in event:
                row["knowledge_ids"] = event["knowledge_ids"]
            if "retrieved_card_ids" in event:
                row["retrieved_card_ids"] = event["retrieved_card_ids"]
            if row.get("diagnostic"):
                # Retain categories and counters without exporting raw build logs.
                row["diagnostic"] = {
                    k: v for k, v in row["diagnostic"].items() if k != "raw_error"
                }
            args = event.get("arguments", {})
            row["arguments"] = {
                k: args[k]
                for k in (
                    "task_id",
                    "workload_id",
                    "target_id",
                    "backend",
                    "doc_topic",
                    "parent_run_id",
                    "run_id",
                )
                if k in args
            }
            req = args.get("request_json")
            if isinstance(req, dict):
                row["arguments"]["request_json"] = {
                    k: req[k] for k in ("action", "run_id", "base_run_id") if k in req
                }
            data = event.get("summary", {})
            response = event.get("response", {})
            if data:
                perf = data.get("performance") or {}
                row["roi_cycles"] = perf.get("roi_cycles")
                if perf.get("timing_unit") == "model_steps":
                    row.update(
                        timing_unit="model_steps",
                        model_steps=perf["model_steps"],
                        guest_retired=perf["instructions"],
                    )
                for k in (
                    "gate_status",
                    "shape_buckets",
                    "promoted_to_best",
                    "skipped_buckets",
                    "next_block_check",
                    "soc_counters",
                    "vs_direct_parent",
                    "vs_initial_baseline",
                    "causal_counters",
                    "vs_parent",
                    "vs_best",
                    "decision_hint",
                    "restore_target",
                    "workload_profile",
                    "failed_stage",
                    "normalized_asm_hash",
                ):
                    if k in data:
                        row[k] = data[k]
                base = root / row["run_id"] / "source"
                row["source_sha256"] = {
                    p.name: digest(p) for p in sorted(base.glob("*.mlir"))
                }
            if "source_sha256" in response:
                row["source_sha256"] = response["source_sha256"]
            if "cycles_delta" in response:
                row["cycles_delta"] = response["cycles_delta"]
            stream.write(
                json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            )


def archived_trial(folder, row):
    """Previous suites are read-only statistics, never eligible for adoption."""
    if "gate_status" in row or not (folder / "suite.json").is_file():
        return False
    old = read(folder / "suite.json")
    if old["fingerprint"] == Suite(row["workload_id"]).fingerprint:
        return False
    frozen = SimpleNamespace(
        spec=read(folder / "workload_spec.json"),
        fingerprint=old["fingerprint"],
        manifest=lambda: old,
        inputs={c["id"]: c["input_sha256"] for c in old["cases"]},
    )
    receipt = trusted(folder, "trial")
    if not receipt or not receipt["passed"] or read(folder / "trial.json") != receipt:
        return False
    try:
        if binding(folder, row, frozen) != receipt["binding"]:
            return False
    except (OSError, ValueError):
        return False
    for phase in ("acceptance", "release"):
        proof = trusted(folder, phase)
        if proof and (not proof["passed"] or proof["binding"] != receipt["binding"]):
            return False
    return True


def analyze(root, accept=False, final_source=None, check_boundaries=False):
    rows = [
        json.loads(line)
        for line in (root / "trajectory.jsonl").read_text().splitlines()
    ]
    trials = [r for r in rows if r["tool"] == "eval_kernel" and "summary" in r]
    successes = [r for r in trials if r["status"] == "ok"]
    if not successes or len({r["summary"]["config_sha256"] for r in trials}) != 1:
        raise ValueError("need a single configuration and at least one passing run")
    first = successes[0]
    formal = accept or check_boundaries or final_source is not None
    if formal and not validate(root / first["run_id"], first["summary"]):
        raise ValueError("no verified baseline")
    archived = False
    for best in sorted(
        successes, key=lambda r: r["summary"]["performance"]["roi_cycles"]
    ):
        folder = root / best["run_id"]
        if formal:
            validate(folder, best["summary"])
        search, verdict, reason = status(folder, best["summary"])
        if verdict == "passed" or (not formal and search):
            break
        if (
            not formal
            and verdict == "unverified"
            and archived_trial(folder, best["summary"])
        ):
            archived = True
            reason = "historical evidence only; current suite requires a new evaluation"
            break
    else:
        raise ValueError("no eligible candidate after independent checks")
    hashes = {p.name: digest(p) for p in (folder / "source").iterdir()}
    artifacts = read(folder / "artifacts.json")
    for name, observed in hashes.items():
        if artifacts.get("source/" + name, observed) != observed:
            raise ValueError("archived source differs from evaluated kernel")
    if final_source:
        files = (
            list(final_source.glob("*")) if final_source.is_dir() else [final_source]
        )
        supplied = {
            p.name: digest(p) for p in files if p.is_file() and p.name in hashes
        }
        if (
            not supplied
            or (final_source.is_dir() and supplied.keys() != hashes.keys())
            or any(hashes[k] != v for k, v in supplied.items())
        ):
            raise ValueError("final source differs from best run")
    checks = []
    for trial in successes:
        outcome = status(root / trial["run_id"], trial["summary"])[1]
        if outcome not in ("unverified", "rejected"):
            checks.append(outcome == "passed")
    actions = Counter()
    invalid = 0
    profiled = set()
    active = set()
    model_actions = Counter()
    submitted = sum(requested_by_model(r) for r in trials)
    fields_by_run = {}
    previous = None
    history = []
    hits = []
    for row in rows:
        if row["tool"] == "query_profile":
            req = row["arguments"].get("request_json")
            if isinstance(req, str):
                try:
                    req = json.loads(req)
                except ValueError:
                    req = None
            action = req.get("action") if isinstance(req, dict) else None
            if not isinstance(action, str):
                action = "invalid"
            actions[action] += 1
            if requested_by_model(row):
                model_actions[action] += 1
                active.add(len(history))
            invalid += row["status"] == "error"
            if previous and row["status"] in ("ok", "unsupported", "trace_required"):
                profiled.add(previous["run_id"])
        if row["tool"] != "eval_kernel" or "summary" not in row:
            continue
        data = dict(
            run_id=row["run_id"],
            parent_run_id=row.get("parent_run_id"),
            origin=row.get("origin", "unspecified"),
            hypothesis=row["hypothesis"],
            status=row["status"],
            failed_stage=failure_stage(root, row),
            gate_status=row["summary"].get("gate_status"),
            cycles=None,
            target_decreased=None,
        )
        history.append(data)
        if row["status"] != "ok":
            continue
        metrics = read(root / row["run_id"] / "metrics.json")
        data["cycles"] = metrics["roi_cycles"]
        data["instructions"] = metrics["instructions"]
        data["utilization"] = metrics["utilization"]
        fields = {
            **metrics,
            **metrics["memory"],
            **metrics["isa_mix"],
            **metrics.get("inst_counts", {}),
            **metrics.get("traffic_breakdown", {}),
            **row["summary"].get("asm_summary", {}),
            **(metrics["stalls"] or {}),
        }
        if row["summary"].get("target_id") == "ra_cmodel":
            fields.update(
                model_steps=metrics["roi_cycles"], guest_retired=metrics["instructions"]
            )
        tag = re.match(r"\[([\w.]+)\]", row["hypothesis"])
        fields_by_run[row["run_id"]] = fields
        parent = (
            fields_by_run.get(row.get("parent_run_id"))
            if row.get("parent_run_id")
            else (previous["fields"] if previous else None)
        )
        if tag and parent:
            key = tag[1]
            a, b = parent.get(key), fields.get(key)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                data.update(target_decreased=b < a, before=a, after=b)
                hits.append(b < a)
        previous = dict(fields=fields, run_id=row["run_id"])
    p, q = (r["summary"]["performance"] for r in (first, best))
    compiled = [r for r in trials if r["summary"]["compiled"]]
    audited = [r for r in compiled if (r["summary"]["audit"] or {}).get("pass")]
    passed = [r for r in audited if (r["summary"]["correctness"] or {}).get("pass")]
    result = dict(
        workload=first["summary"]["workload_id"],
        baseline=p["roi_cycles"],
        best=q["roi_cycles"],
        best_run=best["run_id"],
        ranking="archived_trial"
        if archived
        else "accepted_best"
        if formal
        else "trial_best",
        validation=verdict,
        validation_reason=reason,
        shape_bucket_rejected=[
            r["run_id"]
            for r in successes
            if r["summary"].get("gate_status", "passed") != "passed"
        ],
        shape_buckets=best["summary"].get("shape_buckets"),
        gate_status=best["summary"].get("gate_status"),
        boundary_rejected=[
            r["run_id"]
            for r in successes
            if status(root / r["run_id"], r["summary"])[1] == "failed"
        ],
        best_source_sha256=hashes,
        speedup=p["roi_cycles"] / q["roi_cycles"],
        evaluations=len(trials),
        compile_rate=rate(len(compiled), len(trials)),
        audit_rate=rate(len(audited), len(compiled)),
        functional_rate=rate(len(passed), len(audited)),
        acceptance_rate=rate(sum(checks), len(checks)),
        acceptance_checks=len(checks),
        profile_rate=rate(len(profiled), len(successes)),
        model_profile_rate=rate(
            len({i for i in active if i < len(history)}), submitted
        ),
        model_actions=dict(model_actions),
        model_rounds=submitted,
        backend=first["summary"]["backend"],
        timing_unit=p.get("timing_unit", "roi_cycles"),
        actions=dict(actions),
        invalid_request_rate=rate(invalid, sum(actions.values())),
        saved_timing_runs=sum(
            r["summary"].get("failed_stage") in ("audit", "functional") for r in trials
        ),
        hypothesis_hit_rate=rate(sum(hits), len(hits)),
        tagged_trials=len(hits),
        clients=sorted({r["client"] for r in rows}),
        models=sorted({r["model"] for r in rows}),
        interfaces=sorted({r["interface_mode"] for r in rows}),
        history=history,
    )
    for key in ("effective_compute_util", "roofline_efficiency"):
        a, b = p["utilization"][key], q["utilization"][key]
        result["delta_" + key] = b - a if None not in (a, b) else None
    result.update(diagnostic_rates(rows))
    result.update(audit_loop(rows, root, history))
    return result


def markdown(r):
    unit = (
        "model steps (boot to idle)"
        if r.get("timing_unit") == "model_steps"
        else "ROI cycles"
    )
    lines = [
        f"# AKO-Sim · {r['workload']} · {r['ranking']}",
        "",
        f"**{r['baseline']:,} → {r['best']:,} {unit}** · {r['speedup']:.4f}×",
        "",
        " | ".join(", ".join(r[k]) for k in ("clients", "models", "interfaces")),
        "",
        f"Auto parent coverage {r['auto_parent_diff_coverage']} · no-op {r['noop_eval_count']} · regression responses {r['regression_responses']}/{r['regression_hints']}",
        "",
        f"| Run | Hypothesis | {unit} | Target fell | Gate |",
        "|---|---|---:|---|---|",
    ]
    for item in r["history"]:
        h = item["hypothesis"].replace("|", "/").replace("\n", " ")
        flag = {True: "yes", False: "no", None: "—"}[item["target_decreased"]]
        lines.append(
            f"| {item['run_id']} | {h} | {item['cycles'] or item['status']} | {flag} | {item.get('gate_status') or '—'} |"
        )
    lines.extend(["", "## Metrics", "", "| Metric | Value |", "|---|---:|"])
    for key, value in r.items():
        if isinstance(value, (list, dict)) or key in (
            "workload",
            "baseline",
            "best",
            "speedup",
        ):
            continue
        if value is None:
            value = "unavailable"
        elif isinstance(value, float):
            value = (
                f"{value:.2%}"
                if key.endswith(("rate", "coverage"))
                else f"{value * 100:+.5f} pp"
            )
        lines.append(f"| {key} | {value} |")
    lines.extend(["", "## Autonomy audit", "", "| Metric | Value |", "|---|---|"])
    for k, v in {**r["autonomy_check"], **r["time_spent_on_syntax_vs_perf"]}.items():
        lines.append(f"| {k} | {v} |")
    lines.extend(["", "## Profile calls", ""])
    lines.extend(
        f"- {k} × {v} (model requests {r['model_actions'].get(k, 0)})"
        for k, v in r["actions"].items()
    )
    if not r["actions"]:
        lines.append("No profile calls.")
    lines.extend(
        [
            "",
            "Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. "
            "Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. "
            "Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--public-trace",
        action="store_true",
        help="also export compact JSONL next to the report",
    )
    parser.add_argument("--final-source", type=Path)
    parser.add_argument("--accept-best", action="store_true")
    parser.add_argument(
        "--check-boundaries",
        action="store_true",
        help="alias for --accept-best (all mandatory checks)",
    )
    args = parser.parse_args()
    root = task_dir(args.task)
    report = analyze(root, args.accept_best, args.final_source, args.check_boundaries)
    out = args.out or root / "report"
    out.parent.mkdir(parents=True, exist_ok=True)
    save(out.with_suffix(".json"), report)
    out.with_suffix(".md").write_text(markdown(report))
    if args.public_trace:
        public_trace(root, out.with_suffix(".jsonl"))
    print(out.with_suffix(".md"))
