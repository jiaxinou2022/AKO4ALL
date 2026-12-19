from evaluation.workloads import matmul, moe, rms
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import yaml

from backends.base import (
    BackendCapabilities,
    BuildResult,
    SimRunResult,
    SimulatorBackend,
    VerifyResult,
)
from backends.gem5.codegen import assembly, environment
from backends.gem5.trace_parser import events, hotspots, parse_stats
from core.auditor import audit_disassembly, audit_source, snapshot
from core.target_loader import dependencies

HERE = Path(__file__).parent
MAPPING = yaml.safe_load((HERE / "counter_mapping.yaml").read_text())


def execute(cmd, log, timeout, **kwargs):
    with log.open("wb") as stream:
        proc = subprocess.Popen(
            cmd,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            **kwargs,
        )
        try:
            status = proc.wait(timeout)
        except BaseException:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
    if status:
        output = log.read_text(errors="replace")
        # gem5 appends a native backtrace after the actionable error.
        diagnostic = re.search(
            r"^.*?(?:panic:|fatal:|error:|assertion .*failed).*$", output, re.M | re.I
        )
        detail = diagnostic[0][:510] if diagnostic else output[-510:]
        raise RuntimeError(f"{log.name}: exit {status}: {detail}")


def generate(spec, seed):
    return {
        "evaluation.workloads.matmul:generate": matmul.generate,
        "evaluation.workloads.moe:generate": moe.generate,
        "evaluation.workloads.rms:generate": rms.generate,
    }[spec["golden_ref"]](spec, seed)


def compare(actual, expected):
    if actual == expected:
        return VerifyResult(True, 0, 0.0)
    if len(actual) != len(expected):
        return VerifyResult(
            False, None, None, {"length": len(actual), "expected": len(expected)}
        )
    first = None
    absolute = relative = 0
    for i, (a, b) in enumerate(zip(actual, expected)):
        if a != b:
            if first is None:
                first = {"byte_offset": i, "actual": a, "expected": b}
            absolute = max(absolute, abs(a - b))
            relative = max(relative, abs(a - b) / max(1, b))
    return VerifyResult(False, absolute, relative, first)


class Gem5Backend(SimulatorBackend):
    def __init__(self, pack):
        super().__init__(pack)
        self.deps = dependencies(pack)
        self.tc = pack["toolchain"]
        self.config = self.tc["simulators"]["gem5"]
        self.cpu = os.getenv("AKO_FUNCTIONAL_CPU", self.config["functional_cpu"])
        if self.cpu not in ("atomic", "minor"):
            raise ValueError("invalid functional CPU")

    def capabilities(self):
        metrics = {k: True if v is not None else None for k, v in MAPPING.items()}
        for key in (
            "memory_bytes",
            "ifetch_bytes",
            "data_read_bytes",
            "data_write_bytes",
            "total_dram_bytes",
            "ifetch_share",
            "inst_counts",
            "traffic_breakdown",
        ):
            metrics[key] = True
        for key in ("matrix_classes", "op_classes"):
            metrics.pop(key, None)
        # Resolve optional counters from actual ROI dumps, never from a filename.
        for key in (
            "fetch_starved_cycles",
            "mem_wait_cycles",
            "ame_busy_cycles",
            "dep_stall_cycles",
            "ame_overlap_cycles",
        ):
            metrics[key] = None
        return BackendCapabilities(
            ["summary", "detailed"],
            [
                "get_isa_mix",
                "get_memory_hierarchy",
                "get_hotspot_pcs",
                "get_pipeline_window",
                "diff_runs",
            ],
            metrics,
            self.cpu,
        )

    def build(self, source_path, target_pack, out_dir):
        project = self.deps / self.tc["project"]
        src = out_dir / "source"
        snapshot(source_path, target_pack, src, project)
        audit_source(src, target_pack["isa_manifest"])
        return self.build_prepared(out_dir)

    def build_prepared(self, out_dir):
        """Compile the already snapshotted, prechecked and audited source."""
        project = self.deps / self.tc["project"]
        src = out_dir / "source"
        dest = out_dir / "build"
        env = environment(self.deps, src, dest)
        env["AME_DRIVER_SOURCE"] = str(project / self.tc["roi_driver"])
        dest.mkdir()
        reused = []
        for name in self.tc["source_files"]:
            raw, hit = assembly(src / name, self.pack, out_dir.parent, generate=False)
            if hit:
                (dest / Path(name).with_suffix(".s")).write_bytes(raw)
                reused.append(name)
        (out_dir / "codegen_cache.json").write_text(json.dumps({"asm_reused": reused}))
        command = list(self.tc["build"])
        command[1] = HERE.parents[1] / command[1]
        env["AME_ELF"] = self.tc["elf"]
        if self.tc["elf"] != "moe_ame.elf":
            env["AME_DRIVER_SOURCE"] = str(self.driver(out_dir))
            command[2] = Path(self.tc["elf"]).stem
        execute(command, out_dir / "compile.log", 120, cwd=project, env=env)
        elf = dest / self.tc["elf"]
        dis = out_dir / "kernel.dis"
        tool, *flags = self.tc["objdump"]
        execute([self.deps / tool, *flags, elf], dis, 20)
        return BuildResult(elf, dis)

    def driver(self, root, guard=False):
        project = self.deps / self.tc["project"]
        code = (project / self.tc["roi_driver"]).read_text()
        if self.tc["elf"] != "moe_ame.elf":
            name = {"rmsnorm.elf": "rmsnorm", "matmul.elf": "ame_matmul"}[
                self.tc["elf"]
            ]
            code = (
                code[: code.index("int main(")]
                + (
                    HERE.parents[1] / "evaluation/workloads" / name / "main.c"
                ).read_text()
            )
        if guard:
            code = (
                code[: code.index("static void *allocate")]
                + (HERE / "guard.inc").read_text()
                + code[code.index("static void *read_buffer") :]
            )
            code = code.replace(
                "  return result;\n}\n\nstatic void *output_buffer",
                "  snapshot_input(result, size);\n  return result;\n}\n\nstatic void *output_buffer",
            )
            code = code.replace("0xa5, size", "0x5a, size").replace(
                "  close_file(input);",
                "  if (!guards_ok()) return 42;\n  close_file(input);",
            )
            code = (
                code.replace(
                    "    struct measurement begin = begin_measurement();",
                    "    stamp=1; struct measurement begin = begin_measurement();",
                )
                .replace(
                    "  struct measurement begin = begin_measurement();",
                    "  stamp=1; struct measurement begin = begin_measurement();",
                )
                .replace(
                    "      begin = begin_measurement();",
                    "      stamp=1; begin = begin_measurement();",
                )
                .replace(
                    "= end_measurement(begin);", "= end_measurement(begin); stamp=2;"
                )
            )
            if (
                "snapshot_input(result, size)" not in code
                or "if (!guards_ok())" not in code
            ):
                raise ValueError("guard insertion failed")
        path = root / "driver.c"
        path.write_text(code)
        return path

    def guarded_elf(self, root):
        dest = root / "guard"
        dest.mkdir(exist_ok=True)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("AME_", "BUDDY_", "LLVM_"))
        }
        env.update(
            AME_DEPS_ROOT=str(self.deps),
            AME_BUILD_DIR=str(dest),
            AME_DRIVER_SOURCE=str(self.driver(dest, True)),
            AME_ELF=self.tc["elf"],
        )
        base = root / "build"
        objects = [base / Path(f).with_suffix(".o") for f in self.tc["source_files"]]
        execute(
            ["bash", HERE / "special.sh", "guard", base, *objects],
            dest / "compile.log",
            60,
            cwd=self.deps / self.tc["project"],
            env=env,
        )
        return dest / self.tc["elf"]

    def _config(self, root, where, atomic):
        from core.auditor import digest

        if digest(self.deps / self.config["config"]) != self.config.get(
            "config_sha256"
        ):
            raise ValueError(
                "upstream gem5 configuration changed, review ako_config.py"
            )
        source = (HERE / "ako_config.py").read_text()
        path = where / "config.py"
        path.write_text(source + (HERE / "probe.inc").read_text())
        args = [path, "--cpu", "atomic" if atomic else "minor"]
        if not atomic:
            pcs = audit_disassembly(root / "kernel.dis", self.pack["isa_manifest"])
            args.extend(["--roi-pcs", *map(str, pcs)])
        return args

    def _simulate(self, elf, spec, where, timeout, atomic=False, debug=(), seed=42):
        where.mkdir(parents=True, exist_ok=True)
        payload, expected = generate(spec, seed)
        (where / "input.bin").write_bytes(payload)
        cfg = self._config(elf.parent.parent, where, atomic)
        # A fixed guest argv length keeps semihosting from shifting DRAM state.
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="ako-") as tmp:
            d = Path(tmp)
            case = spec["workload_id"]
            (d / "build").symlink_to(elf.parent)
            (d / case).symlink_to(where)
            req = d / f"{case}.bin"
            req.symlink_to(where / "input.bin")
            output = d / case / "output.bin"
            output.unlink(missing_ok=True)
            cmd = [
                self.deps / self.config["executable"],
                "-d",
                where,
                *debug,
                *cfg,
                "--cmd",
                f"{d / 'build' / elf.name} {req} {output}",
            ]
            execute(cmd, where / "gem5.log", timeout)
            if spec["golden_ref"] == "evaluation.workloads.rms:generate":
                return rms.compare(output.read_bytes(), expected, spec["tolerance"])
            return compare(output.read_bytes(), expected)

    def verify_functional(self, elf_path, workload_spec):
        check = self._simulate(
            elf_path,
            workload_spec,
            elf_path.parent.parent / "functional",
            60,
            atomic=self.cpu == "atomic",
        )
        if not check.passed:
            return check
        # Challenge fixed-answer kernels before any timing run.
        return self._simulate(
            elf_path,
            workload_spec,
            elf_path.parent.parent / "challenge",
            60,
            atomic=self.cpu == "atomic",
            seed=73,
        )

    def accept(self, elf_path, workload_spec, seed):
        return self._simulate(
            elf_path,
            workload_spec,
            elf_path.parent.parent / "acceptance",
            60,
            atomic=self.cpu == "atomic",
            seed=seed,
        )

    def check_boundary(self, elf_path, workload_spec, seed):
        # Extra correctness cases never replace the timed input or its ROI.
        folder = elf_path.parent.parent / f"boundary-{workload_spec['shapes'][2]}"
        return self._simulate(
            elf_path, workload_spec, folder, 60, atomic=self.cpu == "atomic", seed=seed
        )

    def run_perf(
        self,
        elf_path,
        workload_spec,
        trace_level="summary",
        timeout_s=120,
        *,
        window=None,
    ):
        where = elf_path.parent.parent / "perf"
        debug = []
        if trace_level == "detailed" and window:
            start, end = window
            where = where / f"trace-{start}-{end}"
            debug = [
                "--debug-flags=Exec,-ExecSymbol",
                "--debug-file=exec.log",
                f"--debug-start={start}",
                f"--debug-end={end}",
            ]
        elif trace_level != "summary":
            raise ValueError("a bounded trace window is required")
        now = time.monotonic()
        check = self._simulate(elf_path, workload_spec, where, timeout_s, debug=debug)
        if not check.passed:
            raise ValueError(f"timing output differs: {check.first_error}")
        text = (where / "gem5.log").read_text()
        rois = re.findall(r"AME_ROI name=(\w+) cycles=(\d+) instructions=(\d+)", text)
        ticks = list(map(int, re.findall(r"^ROI_TICK (\d+)", text, re.M)))
        if [r[0] for r in rois] != workload_spec["roi"] or len(ticks) != 2 * len(rois):
            raise ValueError("incomplete ROI")
        (where / "roi.json").write_text(json.dumps({"rois": rois, "ticks": ticks}))
        return SimRunResult(where, time.monotonic() - now)

    def parse_summary_metrics(self, run_artifacts, target_pack):
        folder = run_artifacts.directory
        roi = json.loads((folder / "roi.json").read_text())
        return parse_stats(folder / "stats.txt", MAPPING, roi["rois"])

    def parse_detailed_trace(self, run_artifacts, query_req, target_pack):
        root = run_artifacts.directory.parent
        roi = json.loads((root / "perf/roi.json").read_text())
        spec = json.loads((root / "workload_spec.json").read_text())
        index = spec["roi"].index(query_req.get("roi", spec["roi"][0]))
        begin, limit = roi["ticks"][2 * index : 2 * index + 2]
        period = (limit - begin) // int(roi["rois"][index][1])
        start = begin + query_req.get("start_cycle", 0) * period
        end = min(limit, start + query_req.get("cycles", 4096) * period)
        if not begin <= start < end:
            raise ValueError("outside ROI")
        path = root / f"perf/trace-{start}-{end}/exec.log"
        cached = path.exists() and (path.parent / "roi.json").exists()
        if not cached:
            if not query_req.get("auto_reprofile_if_missing", False):
                return {
                    "status": "trace_required",
                    "reason": "set auto_reprofile_if_missing=true",
                }
            self.run_perf(
                root / "build" / self.tc["elf"], spec, "detailed", window=(start, end)
            )
        if json.loads((path.parent / "roi.json").read_text()) != roi:
            raise ValueError("detailed timing does not match summary")
        rows = events(path, begin, period)
        if query_req["action"] == "get_hotspot_pcs":
            asm_path = root / "asm.json"
            sites = (
                json.loads(asm_path.read_text())["sites"] if asm_path.exists() else []
            )
            rows = hotspots(
                rows, root / "kernel.dis", {s["pc"] for s in sites if s["reload"]}
            )
            resolver = (self.deps / self.tc["objdump"][0]).with_name("llvm-addr2line")
            if resolver.exists() and rows:
                top = rows[: query_req.get("top_k", 20)]
                locations = subprocess.check_output(
                    [
                        resolver,
                        "-e",
                        root / "build" / self.tc["elf"],
                        *(row["pc"] for row in top),
                    ],
                    text=True,
                    timeout=10,
                ).splitlines()
                for row, location in zip(top, locations):
                    row["source"] = (
                        location
                        if not location.startswith("??")
                        else (
                            f"kernel.dis:{row['disassembly_line']}"
                            if row["disassembly_line"]
                            else None
                        )
                    )
        else:
            for prev, cur in zip(rows, rows[1:]):
                cur["gap_cycles"] = cur["cycle"] - prev["cycle"]
        return {
            "status": "ok",
            "cached": cached,
            "roi": spec["roi"][index],
            "start_cycle": (start - begin) // period,
            "cycles": (end - start) // period,
            "items": rows,
        }
