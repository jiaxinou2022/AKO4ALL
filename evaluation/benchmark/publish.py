"""Publish a specified, jointly built version. Never pick a per-task minimum."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import geometric_mean

from core.auditor import digest
from core.run_store import comparable, read, runs, save, task_dir
from core.target_loader import identifier
from evaluation.benchmark.gate import status, validate
from evaluation.benchmark.suite import sha


def aggregate(rows, max_regression=0.02):
    if not rows or len({r["source"] for r in rows}) != 1:
        raise ValueError("one common candidate source is required")
    if len({r["workload"] for r in rows}) != len(rows):
        raise ValueError("duplicate workload")
    if (
        len({(r["target"], r["backend"]) for r in rows}) != 1
        or not 0 <= max_regression < 1
    ):
        raise ValueError("inconsistent targets or regression limit")
    groups = defaultdict(list)
    for row in rows:
        if min(row["baseline"], row["cycles"]) <= 0:
            raise ValueError("nonpositive measurement")
        groups[row["input"]["origin"]].append(row)
    return {
        origin: dict(
            items=items,
            geomean=geometric_mean(r["baseline"] / r["cycles"] for r in items),
            regression_limit=max_regression,
            passed=all(
                r["cycles"] <= r["baseline"] * (1 + max_regression) for r in items
            ),
        )
        for origin, items in groups.items()
    }


def bind_bundle(rows, directory):
    """One explicit release directory across disjoint ABIs, no per-task substitutes."""
    files = {
        "source/" + p.name: digest(p)
        for p in directory.glob("*.mlir")
        if p.is_file() and not p.is_symlink()
    }
    used = set()
    bound = []
    for row in rows:
        archived = row["source_files"]
        if (
            not archived
            or sha(archived) != row["source"]
            or any(files.get(k) != v for k, v in archived.items())
        ):
            raise ValueError("evaluated source differs from release bundle")
        used.update(archived)
        bound.append(dict(row, abi_source=row["source"], source=sha(files)))
    if used != files.keys():
        raise ValueError("untested MLIR in release bundle")
    return bound


def measure(task, run):
    root = task_dir(task)
    folder = root / identifier(run)
    row = read(folder / "summary.json")
    if row["run_id"] != run or not status(folder, row)[0]:
        raise ValueError(f"ineligible candidate {task}/{run}")
    baseline = next(
        (r for r in reversed(list(runs(task))) if r["status"] == "ok"), None
    )
    if not baseline:
        raise ValueError("missing baseline")
    if not comparable(row, baseline):
        raise ValueError("different baselines")
    for item in (baseline, row):
        path = root / identifier(item["run_id"])
        if (
            not validate(path, item)
            or not validate(path, item, release=True)
            or status(path, item)[2] != "released"
        ):
            raise ValueError(f"release verification failed for {task}/{path.name}")
    files = read(folder / "artifacts.json")
    suite = read(folder / "suite.json")
    sources = {k: v for k, v in files.items() if k.startswith("source/")}
    return dict(
        workload=row["workload_id"],
        target=row["target_id"],
        backend=row["backend"],
        timing_unit=row["performance"].get("timing_unit", "roi_cycles"),
        task=task,
        run=run,
        baseline_run=baseline["run_id"],
        source=sha(sources),
        source_files=sources,
        input=suite["input"],
        input_sha256=next(
            c["input_sha256"] for c in suite["cases"] if c["id"] == "perf_0"
        ),
        baseline=baseline["performance"]["roi_cycles"],
        cycles=row["performance"]["roi_cycles"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", help="task/run_id")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--max-regression", type=float, default=0.02)
    parser.add_argument(
        "--bundle", type=Path, help="release directory for multiple kernel ABIs"
    )
    args = parser.parse_args()
    rows = [measure(*r.split("/")) for r in args.runs]
    if args.bundle:
        rows = bind_bundle(rows, args.bundle)
    report = aggregate(rows, args.max_regression)
    save(args.out, report)
    if not all(v["passed"] for v in report.values()):
        raise SystemExit("regression limit exceeded")
