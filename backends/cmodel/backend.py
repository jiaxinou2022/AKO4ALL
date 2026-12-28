"""Bare-metal RA operator runner. A model step is one runtime.step(), not a cycle."""

import json
import re
import shutil
import struct
import time
from pathlib import Path

from backends.base import (
    BackendCapabilities,
    BuildResult,
    CanonicalMetrics,
    SimulatorBackend,
    SimRunResult,
)
from backends.gem5.backend import compare, execute, generate
from core.auditor import digest, snapshot
from core.target_loader import dependencies

HERE = Path(__file__).resolve().parent


def request(spec, payload, guard=False):
    """Pack disjoint buffers and poison the output. Never pass oracle bytes."""
    if spec["workload_id"] == "ame_matmul":
        (tiles,) = spec["shapes"]
        length = 64 * tiles
        buffers = [payload[8 : 8 + length], payload[8 + length :]]
    elif spec["workload_id"] == "expand_tail":
        n, k, width = spec["shapes"]
        end = 96 + n * width
        masks = end + n * k * 4
        buffers = [payload[96:end], payload[end:masks], payload[masks:]]
        length = (n * k + 3) * width
    else:
        raise ValueError("unsupported CModel workload")
    if sum(map(len, buffers)) + length + 4096 > 2**21:
        raise ValueError("case exceeds SPM")
    gap = 256 if guard else 64
    data = bytearray()
    args = []
    for buf in [*buffers, bytes([0x5A if guard else 0xA5]) * length]:
        data.extend(bytes([0x35 if guard else 0xCA]) * (gap + (-len(data) % 64)))
        start = len(data)
        args.append(0x10000000 + start)
        data.extend(buf)
    data.extend(b"\x73" * gap)
    args.extend(spec["shapes"])
    args.extend([0] * (7 - len(args)))
    return struct.pack("<10Q", *args, len(data), start, length) + data


class CModelBackend(SimulatorBackend):
    def capabilities(self):
        if self.pack["target_id"] != "ra_cmodel":
            return BackendCapabilities([], [], {}, "unsupported")
        return BackendCapabilities(
            ["summary"],
            ["diff_runs", "get_hotspot_pcs"],
            dict(
                model_steps=True,
                instructions=True,
                roi_cycles=None,
                stalls=None,
                memory_bytes=None,
            ),
            "KmhSoc TCM ELF + SPM differential",
        )

    def build(self, source_path, target_pack, out_dir):
        snapshot(source_path, target_pack, out_dir / "source", HERE.parents[1])
        return self.build_prepared(out_dir)

    def build_prepared(self, root):
        build = root / "build"
        build.mkdir()
        tc = self.pack["toolchain"]
        name = Path(tc["source_files"][0]).stem
        execute(
            ["bash", HERE / "build.sh", dependencies(self.pack), name],
            root / "build.log",
            60,
            cwd=build,
        )
        return BuildResult(build / tc["elf"], root / "kernel.dis")

    def guarded_elf(self, root):
        elf = root / "build" / self.pack["toolchain"]["elf"]
        folder = root / "guard"
        folder.mkdir(exist_ok=True)
        return shutil.copyfile(elf, folder / elf.name)

    def _simulate(self, elf, spec, where, timeout, atomic=False, debug=(), seed=42):
        engine = self.pack["toolchain"]["simulators"]["cmodel"]
        runner = Path(engine["runner"])
        if not runner.is_file() or engine["sha256"] != digest(runner):
            raise ValueError(
                "missing or changed RA runner, run bash backends/cmodel/build_runner.sh"
            )
        where.mkdir(parents=True, exist_ok=True)
        payload, expected = generate(spec, seed)
        if spec["workload_id"] == "expand_tail":
            expected = expected[32:]  # host protocol header, no guest data
        (where / "input.bin").write_bytes(payload)
        packet = where / "request.bin"
        packet.write_bytes(request(spec, payload, bool(debug)))
        output = where / "output.bin"
        output.unlink(missing_ok=True)
        execute([runner, elf, packet, output], where / "model.json", timeout)
        return compare(output.read_bytes(), expected)

    def verify_functional(self, elf_path, workload_spec):
        for name, seed in [("functional", 42), ("challenge", 73)]:
            check = self._simulate(
                elf_path, workload_spec, elf_path.parent.parent / name, 60, seed=seed
            )
            if not check.passed:
                return check
        return check

    def run_perf(self, elf_path, workload_spec, trace_level="summary", timeout_s=120):
        start = time.monotonic()
        folder = elf_path.parent.parent / "perf"
        if not self._simulate(elf_path, workload_spec, folder, timeout_s).passed:
            raise ValueError("timed output differs")
        return SimRunResult(folder, time.monotonic() - start)

    def parse_summary_metrics(self, run_artifacts, target_pack):
        stats = json.loads((run_artifacts.directory / "model.json").read_text())
        return CanonicalMetrics(
            stats["model_steps"],
            stats["guest_retired"],
            committed_insts=stats["guest_retired"],
        )

    def parse_detailed_trace(self, run_artifacts, query_req, target_pack):
        folder = run_artifacts.directory
        samples = json.loads((folder / "model.json").read_text())["pc_step_samples"]
        asm = dict(
            re.findall(
                r"^\s*([\da-f]+):\s+[\da-f]+\s+(.+)$",
                (folder.parent / "kernel.dis").read_text(),
                re.M,
            )
        )
        return dict(
            status="ok",
            scope="whole guest, PC before each model step",
            rows=[
                dict(pc=pc, steps=n, asm=asm.get(pc))
                for pc, n in sorted(samples.items(), key=lambda x: -x[1])[
                    : query_req.get("top_k", 10)
                ]
            ],
        )
