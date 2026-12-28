"""SoC transport for a prepacked signed Ztt GEMM and dense RVV expand."""

import json
import struct
from pathlib import Path

from backends.base import BuildResult
from backends.cmodel.backend import CModelBackend, request
from backends.gem5.backend import compare, execute, generate
from core.auditor import digest
from core.target_loader import dependencies

HERE = Path(__file__).resolve().parent
BASE = 0x10000000


def partition(tiles, harts):
    if not 1 <= tiles <= 256 or harts not in (1, 2, 4):
        raise ValueError("expected 1..256 tiles and 1, 2 or 4 harts")
    active = min(tiles, harts)
    return [(tiles * h // active, tiles * (h + 1) // active) for h in range(active)]


def matrix_packet(payload, harts, guard):
    (tiles,) = struct.unpack_from("<Q", payload)
    shards = partition(tiles, harts)
    values = struct.unpack_from(f"<{16 * (tiles + 1)}i", payload, 8)
    if any(abs(v) > 16 for v in values):
        raise ValueError("i32 input outside declared [-16,16] contract")

    # M1 and M2 (B transposed) consume four 32-byte rows per 128-byte block.
    def padded(row):
        return struct.pack("<4b28x", *row)

    a = b"".join(padded(values[i : i + 4]) for i in range(0, tiles * 16, 4))
    b = b"".join(padded(values[-16 + j :: 4]) for j in range(4))
    gap = bytes([0xBC if guard else 0xCA]) * (384 if guard else 128)
    data = gap + a + gap + b + gap
    da = BASE + len(gap)
    db = da + len(a) + len(gap)
    start = len(data)
    length = tiles * 512
    data += bytes([0x5A if guard else 0xA5]) * length + gap
    header = struct.pack("<4Q", len(shards), len(data), start, length)
    args = b"".join(
        struct.pack("<7Q", da + lo * 128, db, BASE + start + lo * 512, hi - lo, 0, 0, 0)
        for lo, hi in shards
    )
    return header + args + data


def unpack(data, guard):
    tail = bytes([0x5A if guard else 0xA5]) * 112
    if len(data) % 512 or any(
        data[i + 16 : i + 128] != tail for i in range(0, len(data), 128)
    ):
        raise ValueError("Ztt store modified inactive columns")
    return b"".join(data[i : i + 16] for i in range(0, len(data), 128))


def expand_packet(spec, payload, guard):
    old = request(spec, payload, guard)
    return struct.pack("<Q", 1) + old[56:80] + old[:56] + old[80:]


class SocBackend(CModelBackend):
    def capabilities(self):
        caps = super().capabilities()
        caps.profile_actions.append("get_hart_counters")
        caps.available_metrics.update(ppmu_awake=True, ztt_mma=True, rvv=True)
        return caps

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

    def _simulate(self, elf, spec, where, timeout, atomic=False, debug=(), seed=42):
        engine = self.pack["toolchain"]["simulators"]["cmodel"]
        runner = Path(engine["runner"])
        if not runner.is_file() or digest(runner) != engine["sha256"]:
            raise ValueError(
                "missing or changed SoC runner, run bash backends/cmodel/soc/build_runner.sh"
            )
        where.mkdir(parents=True, exist_ok=True)
        payload, expected = generate(spec, seed)
        is_matrix = spec["workload_id"] == "ame_matmul"
        guard = bool(debug)
        if is_matrix:
            pkt = matrix_packet(payload, int(engine["harts"]), guard)
        else:
            pkt = expand_packet(spec, payload, guard)
            expected = expected[32:]
        (where / "input.bin").write_bytes(payload)
        packet = where / "request.bin"
        packet.write_bytes(pkt)
        output = where / "output.bin"
        output.unlink(missing_ok=True)
        execute([runner, elf, packet, output], where / "model.json", timeout)
        stats = json.loads((where / "model.json").read_text())
        if len(stats["harts"]) != struct.unpack_from("<Q", pkt)[0]:
            raise ValueError("active hart count mismatch")
        for h in stats["harts"]:
            if not h["retired"] or not h["halt_step"] or not h["ppmu_awake"]:
                raise ValueError("missing hart completion or PPMU samples")
            if is_matrix and (
                not h["ztt_mma"]
                or h["ztt_load"] != 3 * h["ztt_mma"]
                or h["ztt_store"] != h["ztt_mma"]
            ):
                raise ValueError("missing native Ztt load/MMA/store sequence")
        result = output.read_bytes()
        return compare(unpack(result, guard) if is_matrix else result, expected)

    def parse_summary_metrics(self, run_artifacts, target_pack):
        metrics = super().parse_summary_metrics(run_artifacts, target_pack)
        stats = json.loads((run_artifacts.directory / "model.json").read_text())
        harts = stats["harts"]
        metrics.inst_counts = {
            key: sum(h[key] for h in harts)
            for key in ("rvv", "ztt_load", "ztt_mma", "ztt_store")
        }
        metrics.inst_counts["committed_insts"] = metrics.instructions
        metrics.memory["soc"] = {
            k: v for k, v in stats.items() if k != "pc_step_samples"
        }
        return metrics

    def parse_detailed_trace(self, run_artifacts, query_req, target_pack):
        if query_req["action"] == "get_hart_counters":
            return dict(
                status="ok",
                **json.loads(
                    (run_artifacts.directory.parent / "metrics.json").read_text()
                )["memory"]["soc"],
            )
        result = super().parse_detailed_trace(run_artifacts, query_req, target_pack)
        result["scope"] = "PC samples across non-halted harts, not retired counts"
        return result
