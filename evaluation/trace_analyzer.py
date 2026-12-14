"""Analyze a single task, optionally checking the winner on held-out input."""

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backends.registry import get_backend
from core.auditor import audit_disassembly, digest
from core.run_store import read, save, task_dir
from core.target_loader import load_target, load_workload


def rate(n, d):
    return n / d if d else None


def validate(folder, summary):
    pack = load_target(summary["target_id"])
    spec = load_workload(summary["workload_id"])
    if (
        read(folder / "target.json") != pack
        or read(folder / "workload_spec.json") != spec
    ):
        raise ValueError("configuration changed since evaluation")
    for name, value in read(folder / "artifacts.json").items():
        if digest(folder / name) != value:
            raise ValueError(f"changed artifact {name}")
    audit_disassembly(folder / "kernel.dis", pack["isa_manifest"])
    sim = get_backend(summary["backend"], pack)
    elf = folder / "build" / pack["toolchain"]["elf"]
    result = sim.accept(elf, spec, seed=97)
    save(
        folder / "acceptance.json",
        dict(asdict(result), seed=97, elf_sha256=digest(elf)),
    )


def analyze(root, accept=False, final_source=None):
    rows = [
        json.loads(line)
        for line in (root / "trajectory.jsonl").read_text().splitlines()
    ]
    trials = [r for r in rows if r["tool"] == "eval_kernel" and "summary" in r]
    successes = [r for r in trials if r["status"] == "ok"]
    if not successes or len({r["summary"]["config_sha256"] for r in trials}) != 1:
        raise ValueError("need a single configuration and at least one passing run")
    first = successes[0]
    for best in sorted(
        successes, key=lambda r: r["summary"]["performance"]["roi_cycles"]
    ):
        folder = root / best["run_id"]
        verdict = folder / "acceptance.json"
        if accept:
            validate(folder, best["summary"])
        if not verdict.exists() or read(verdict)["passed"]:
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
        path = root / trial["run_id"] / "acceptance.json"
        if path.exists():
            verdict = read(path)
            artifact = root / trial["run_id"]
            elf = (
                artifact / "build" / read(artifact / "target.json")["toolchain"]["elf"]
            )
            if verdict["elf_sha256"] != digest(elf):
                raise ValueError("held-out result belongs to a different binary")
            checks.append(verdict["passed"])
    actions = Counter()
    invalid = 0
    profiled = set()
    active = set()
    model_actions = Counter()
    submitted = sum(r.get("origin") == "model" for r in trials)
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
            if row.get("origin") == "model":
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
            failed_stage=row["summary"].get("failed_stage"),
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
            **(metrics["stalls"] or {}),
        }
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
    return result


def markdown(r):
    lines = [
        f"# AKO-Sim · {r['workload']}",
        "",
        f"**{r['baseline']:,} → {r['best']:,} ROI cycles** · {r['speedup']:.4f}×",
        "",
        " | ".join(", ".join(r[k]) for k in ("clients", "models", "interfaces")),
        "",
        "| Run | Hypothesis | Cycles | Target fell |",
        "|---|---|---:|---|",
    ]
    for item in r["history"]:
        h = item["hypothesis"].replace("|", "/").replace("\n", " ")
        flag = {True: "yes", False: "no", None: "—"}[item["target_decreased"]]
        lines.append(
            f"| {item['run_id']} | {h} | {item['cycles'] or item['status']} | {flag} |"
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
            value = f"{value:.2%}" if key.endswith("rate") else f"{value * 100:+.5f} pp"
        lines.append(f"| {key} | {value} |")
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
    parser.add_argument("--final-source", type=Path)
    parser.add_argument("--accept-best", action="store_true")
    args = parser.parse_args()
    root = task_dir(args.task)
    report = analyze(root, args.accept_best, args.final_source)
    out = args.out or root / "report"
    out.parent.mkdir(parents=True, exist_ok=True)
    save(out.with_suffix(".json"), report)
    out.with_suffix(".md").write_text(markdown(report))
    print(out.with_suffix(".md"))
