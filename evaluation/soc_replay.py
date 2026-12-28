"""Compare a released native ELF at 1, 2 and 4 harts without changing the ranking."""

import argparse
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.registry import get_backend
from core.auditor import digest
from core.run_store import read, save, task_dir
from core.target_loader import identifier
from evaluation.benchmark.gate import status
from evaluation.benchmark.suite import Suite


def replay(task, run):
    root = task_dir(task) / identifier(run)
    row = read(root / "summary.json")
    if row["workload_id"] != "ame_matmul" or status(root, row)[2] != "released":
        raise ValueError(
            "need a released matrix run with its original profile selected"
        )
    pack = read(root / "target.json")
    if not pack["hardware_spec"].get("soc_profile", {}).get("prepacked"):
        raise ValueError("need a native SoC run")
    elf = root / "build" / pack["toolchain"]["elf"]
    suite = Suite("ame_matmul")
    results = {}
    for h in (1, 2, 4):
        # Only the partition changes. Never rebuild, replace the archived
        # profile, or submit a scaling observation to the optimizer.
        config = deepcopy(pack)
        config["toolchain"]["simulators"]["cmodel"].update(
            harts=str(h), profile=f"soc{h}"
        )
        config["hardware_spec"]["soc_profile"].update(
            active_hart_limit=h, mode=f"soc{h}"
        )
        backend = get_backend("cmodel", config)
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "build").symlink_to(elf.parent)
            sim = backend.run_perf(base / "build" / elf.name, suite.spec)
            counters = backend.parse_summary_metrics(sim, config).memory["soc"]
            if digest(sim.directory / "input.bin") != suite.inputs["perf_0"] or digest(
                sim.directory / "output.bin"
            ) != digest(root / "perf/output.bin"):
                raise ValueError("replay input/output differs")
            if len(counters["harts"]) != h:
                raise ValueError("wrong number of active harts")
            if (
                h == pack["hardware_spec"]["soc_profile"]["active_hart_limit"]
                and counters != row["soc_counters"]
            ):
                raise ValueError("counters failed to reproduce")
            results[h] = counters
    if status(root, row)[2] != "released":
        raise ValueError("run changed during replay")
    return dict(
        task=task,
        run=run,
        elf_sha256=digest(elf),
        input_sha256=suite.inputs["perf_0"],
        runner_sha256=pack["toolchain"]["simulators"]["cmodel"]["sha256"],
        timing_unit="model_steps",
        profiles=results,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("runs", nargs="+", help="task/run")
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    save(args.out, [replay(*s.split("/")) for s in args.runs])
