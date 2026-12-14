"""Control arm. Use the legacy benchmark.run after the same safety gates."""

import importlib.util
import tempfile
from pathlib import Path

from backends.base import BackendCapabilities, CanonicalMetrics, SimRunResult
from backends.gem5.backend import Gem5Backend
from core.run_store import read
from evaluation.workloads.moe import generate


class LegacyBenchmark(Gem5Backend):
    def capabilities(self):
        return BackendCapabilities(
            ["summary"], [], {"roi_cycles": True, "instructions": True}, self.cpu
        )

    def run_perf(self, elf_path, workload_spec, trace_level="summary", timeout_s=120):
        if trace_level != "summary":
            raise ValueError("legacy benchmark has no detailed profile")
        module = importlib.util.spec_from_file_location(
            "legacy_ame", self.deps / "transplant/ame/benchmark.py"
        )
        bench = importlib.util.module_from_spec(module)
        module.loader.exec_module(bench)
        case = workload_spec["workload_id"]
        payload, expected = generate(workload_spec)
        where = elf_path.parent.parent / "perf"
        # Same fixed argv lengths as the instrumented backend.
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="ako-") as tmp:
            d = Path(tmp)
            (d / "build").symlink_to(elf_path.parent)
            (d / case).symlink_to(where)
            req = d / f"{case}.bin"
            req.write_bytes(payload)
            result, output = bench.run(
                d / "build" / elf_path.name,
                req,
                d / case / "output.bin",
                where,
                timeout_s,
            )
            (where / "input.bin").write_bytes(payload)
        if output != expected or list(result["roi"]) != workload_spec["roi"]:
            raise ValueError("legacy output or ROI mismatch")
        return SimRunResult(where, result["wall_seconds"])

    def parse_summary_metrics(self, run_artifacts, target_pack):
        data = read(run_artifacts.directory / "result.json")
        return CanonicalMetrics(data["cycles"], data["instructions"])
