"""Audit local Qoder runs and replay the former expand trials in temporary directories."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.registry import get_backend
from core.auditor import digest
from core.run_store import read, save, task_dir
from core.target_loader import ROOT
from evaluation.benchmark import buckets
from evaluation.benchmark.publish import measure
from evaluation.benchmark.suite import Suite
from evaluation.glm54_results import counts, extra_widths
from evaluation.trace_analyzer import analyze, public_trace

OUT = ROOT / "evaluation/reports/glm54_short"
OLD = OUT.parent / "glm54_rag"
SUITE = Suite("expand_tail")
CFG = buckets.config(SUITE, "cmodel")


def history():
    """Retime signed-off archived binaries only as a counterfactual, not a new release."""
    result = {}
    seen = {}
    for number in (2, 4, 6, 8):
        task = f"glm54-rag-{number}"
        old = read(OLD / (task + ".json"))
        root = task_dir(task)
        attempts = {}
        best = base = None
        for trial in old["attempts"]:
            folder = root / trial["run"]
            elf = folder / "build/kernel.elf"
            binary = digest(elf)
            assert binary == trial["elf_sha256"]
            if binary not in seen:
                sim = get_backend("cmodel", read(folder / "target.json"))
                data = {}
                with TemporaryDirectory() as tmp:
                    for row in CFG["buckets"]:
                        width = row["row_bytes"]
                        spec = dict(
                            SUITE.spec, shapes=[*SUITE.spec["shapes"][:-1], width]
                        )
                        dst = Path(tmp) / row["id"]
                        check = sim._simulate(elf, spec, dst, 120, seed=42)
                        if row["role"] == "primary":
                            assert (
                                digest(dst / "input.bin")
                                == old["release"]["input_sha256"]
                            )
                        data[row["id"]] = (
                            buckets.counters(read(dst / "model.json"))
                            if check.passed
                            else None
                        )
                seen[binary] = data
            samples = seen[binary]
            assert samples["primary"]["steps"] == trial["model_steps"]
            if None in samples.values():
                decision = dict(gate_status="incorrect_output", promoted_to_best=False)
            else:
                decision = buckets.assess(
                    CFG,
                    lambda row: samples[row["id"]],
                    attempts.get(trial["parent"]),
                    base,
                    best,
                )
            decision.update(
                run=trial["run"],
                steps={k: v and v["steps"] for k, v in samples.items()},
            )
            if not base:
                base = decision
            if decision["promoted_to_best"]:
                best = decision
            attempts[trial["run"]] = decision
        result[task] = dict(
            trials=[
                {k: d[k] for k in ("run", "steps", "gate_status", "promoted_to_best")}
                for d in attempts.values()
            ],
            original_selected=old["selected"],
            after_scan=old["after_scan"]["run"],
            simulated_best=best["run"],
        )
        print(
            task,
            [(d["steps"], d["gate_status"]) for d in attempts.values()],
            flush=True,
        )
    save(OUT / "history.json", result)


def replay_queries(numbers):
    """Run the exact current search arguments on the historical revision in isolation."""
    queries = []
    for n in numbers:
        task = f"glm54-short-{n}"
        for event in map(
            json.loads, (task_dir(task) / "trajectory.jsonl").read_text().splitlines()
        ):
            if event["tool"] != "search_knowledge" or event["status"] == "error":
                continue
            params = {
                k: v
                for k, v in event["arguments"].items()
                if k in ("query", "kind", "scope", "dialect", "top_k")
            }
            queries.append(
                dict(
                    task=task,
                    step=event["step"],
                    params=params,
                    current=event.get("knowledge_ids", []),
                    mode=event.get("knowledge_mode"),
                )
            )
    with TemporaryDirectory() as tmp:
        archive = subprocess.check_output(
            ["git", "archive", "e55e78b", "core", "targets", "tools"], cwd=ROOT
        )
        subprocess.run(["tar", "-xf", "-", "-C", tmp], input=archive, check=True)
        replay = """import sys,json
from core.knowledge.index_store import search_knowledge
for args in json.load(sys.stdin):
    r=search_knowledge(target="ra_cmodel",**args)
    print(json.dumps(dict(mode=r["mode"],ids=[c["id"] for c in r["matches"]])))
"""
        raw = subprocess.check_output(
            [sys.executable, "-c", replay],
            cwd=tmp,
            text=True,
            input=json.dumps([x["params"] for x in queries]),
        )
        for row, previous in zip(
            queries, map(json.loads, raw.splitlines()), strict=True
        ):
            row["historical"] = previous
            print(row["task"], row["step"], previous["ids"], "->", row["current"])
    save(OUT / "retrieval.json", queries)


def verify(task):
    root = task_dir(task)
    rows = list(map(json.loads, (root / "trajectory.jsonl").read_text().splitlines()))
    assert all(
        x["client"] == "qoder"
        and x["model"] == "glm-5.4"
        and x["mcp_peer"] == "qoder-desktop-mcp-host"
        and x["invocation_source"] == "agent_autonomous"
        for x in rows
    )
    trials = [
        x["summary"] for x in rows if x["tool"] == "eval_kernel" and "summary" in x
    ]
    good = [r for r in trials if r["status"] == "ok"]
    assert len(good) == 3
    old = read(OLD / "glm54-rag-8.json")
    base = root / good[0]["run_id"]
    src = "expand_to_fused.mlir"
    assert digest(base / "source" / src) == old["baseline_source"]["source/" + src]
    assert digest(base / "build/kernel.elf") == old["baseline_elf"]
    assert read(base / "target.json") == read(
        task_dir(old["task"]) / old["release"]["baseline_run"] / "target.json"
    )
    report = analyze(root, accept=True)
    release = measure(task, report["best_run"])
    assert (
        release["input_sha256"] == old["release"]["input_sha256"]
        and release["baseline"] == old["release"]["baseline"]
    )
    selected = root / release["run"]
    data = dict(
        task=task,
        calls=len(rows),
        audit=report["autonomy_check"],
        first_cards=rows[0].get("retrieved_card_ids"),
        precheck=counts(rows),
        search=[],
        issues=[],
        attempts=[],
        release=release,
        restored=digest(ROOT / "candidates" / task / src)
        == digest(selected / "source" / src),
        checks={
            phase: len(read(selected / (phase + ".json"))["checks"])
            for phase in ("acceptance", "release")
        },
    )
    for event in rows:
        if event["tool"] == "search_knowledge":
            data["search"].append(
                dict(
                    step=event["step"],
                    query=event["arguments"]["query"],
                    kind=event["arguments"].get("kind", "all"),
                    mode=event.get("knowledge_mode"),
                    ids=event.get("knowledge_ids", []),
                )
            )
        if event["status"] != "ok":
            data["issues"].append(
                [
                    event["step"],
                    event["tool"],
                    event.get("attempt_kind"),
                    (
                        event.get("response", {}).get("reason")
                        or event.get("summary", {}).get("reason", "")
                    )[:100],
                ]
            )
    for row in trials:
        folder = root / row["run_id"]
        d = {
            k: row[k]
            for k in (
                "run_id",
                "parent_run_id",
                "status",
                "failed_stage",
                "gate_status",
                "promoted_to_best",
            )
            if k in row
        }
        if row["status"] == "ok":
            d.update(
                elf=digest(folder / "build/kernel.elf"),
                steps={k: v["steps"] for k, v in row["shape_buckets"].items()},
                triggered=[
                    v["bucket"]
                    for v in row["shape_buckets"].values()
                    if v["role"] == "guard" and v["status"] == "regressed"
                ],
                boundaries={
                    k: read(folder / "checks" / k / "model.json")["model_steps"]
                    for k in row["spot_checks"]
                    if k.endswith("_shuffled")
                },
            )
        data["attempts"].append(d)
    public_trace(root, OUT / (task + ".jsonl"))
    dest = OUT / "sources" / task
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src).write_bytes((selected / "source" / src).read_bytes())
    print(
        task,
        [(d.get("gate_status"), d.get("steps")) for d in data["attempts"]],
        release["cycles"],
        data["restored"],
        flush=True,
    )
    data["width_scan"] = extra_widths(selected)
    save(OUT / (task + ".json"), data)
    print(
        task,
        "bad widths",
        [w for w, x in data["width_scan"].items() if x is None],
        flush=True,
    )


def probe():
    """Retime the missing width with the performance suite seed, outside the search."""
    seed = SUITE.plan["suites"]["perf"][0]["seed"]
    spec = dict(SUITE.spec, shapes=[*SUITE.spec["shapes"][:-1], 17])
    rows = {}
    hashes = set()
    for i in range(1, 5):
        task = f"glm54-short-{i}"
        data = read(OUT / f"{task}.json")
        samples = []
        for attempt in data["attempts"]:
            if attempt["status"] != "ok":
                continue
            folder = task_dir(task) / attempt["run_id"]
            elf = folder / "build/kernel.elf"
            assert digest(elf) == attempt["elf"]
            sim = get_backend("cmodel", read(folder / "target.json"))
            with TemporaryDirectory() as tmp:
                dst = Path(tmp) / "w17"
                check = sim._simulate(elf, spec, dst, 120, seed=seed)
                assert check.passed
                hashes.add(digest(dst / "input.bin"))
                samples.append(
                    dict(
                        run=attempt["run_id"],
                        **buckets.counters(read(dst / "model.json")),
                    )
                )
        rows[task] = samples
        print(task, [x["steps"] for x in samples])
    assert len(hashes) == 1
    save(
        OUT / "probe17.json",
        dict(seed=seed, shapes=spec["shapes"], input_sha256=hashes.pop(), trials=rows),
    )


def summarize():
    """Summarize matching correctness scans from archived reports, without local runs."""
    base = read(OLD / "glm54-rag-8.json")["width_baseline"]
    assert set(map(int, base)) == set(range(1, 68)) | {4096}
    results = {}
    for directory, prefix, numbers in [
        (OLD, "glm54-rag", (2, 4, 6, 8)),
        (OUT, "glm54-short", (1, 2, 3, 4)),
    ]:
        for i in numbers:
            task = f"{prefix}-{i}"
            data = read(directory / f"{task}.json")
            if directory == OLD:
                assert base == data["width_baseline"]
                choice = data["after_scan"]
                scan = data["width_scans"][choice["run"]]
            else:
                choice = data["release"]
                scan = data["width_scan"]
                assert data["restored"]
                assert (
                    digest(OUT / "sources" / task / "expand_to_fused.mlir")
                    == choice["source_files"]["source/expand_to_fused.mlir"]
                )
            assert scan.keys() == base.keys() and all(scan.values())
            intervals = {}
            for lo, hi, limit in ((1, 15, 10), (16, 31, 8)):
                widths = [str(w) for w in range(lo, hi + 1)]
                origin = sum(base[w] for w in widths)
                steps = sum(scan[w] for w in widths)
                intervals[f"{lo}-{hi}"] = dict(
                    mean_steps=steps / len(widths),
                    vs_baseline_pct=round(100 * (steps - origin) / origin, 2),
                    above_limit=[
                        int(w)
                        for w in widths
                        if scan[w] - base[w] >= 10
                        and 100 * (scan[w] - base[w]) > limit * base[w]
                    ],
                )
            results[task] = dict(
                run=choice["run"],
                primary=choice["cycles"],
                slower_count=sum(scan[w] > base[w] for w in base),
                intervals=intervals,
            )
            print(task, intervals)
    save(OUT / "comparison.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    parser.add_argument("numbers", nargs="*", type=int)
    parser.add_argument("--queries", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.queries:
        replay_queries(args.numbers)
        sys.exit(0)
    if args.history:
        history()
    for n in args.numbers:
        verify(f"glm54-short-{n}")
    if args.probe:
        probe()
    if args.summary:
        summarize()
