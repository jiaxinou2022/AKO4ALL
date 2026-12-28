import json
import os
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "targets"


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", value
    ):
        raise ValueError("invalid identifier")
    return value


def list_targets(root=TARGETS):
    return sorted(p.parent.name for p in root.glob("*/hardware_spec.yaml"))


def load_target(target_id, root=TARGETS):
    base = root / identifier(target_id)
    pack = {"target_id": target_id}
    for name in ("hardware_spec", "isa_manifest", "toolchain"):
        schema = json.loads((root / "_schema" / f"{name}.schema.json").read_text())
        data = yaml.safe_load((base / f"{name}.yaml").read_text())
        Draft202012Validator(schema).validate(data)
        pack[name] = data
    hw = pack["hardware_spec"]
    if hw["bandwidth_level"] not in hw["memory_hierarchy"]:
        raise ValueError("unknown bandwidth_level")
    for key in ("allow", "deny"):
        for pattern in pack["isa_manifest"][key]:
            re.compile(pattern)
    for patterns in pack["isa_manifest"].get("workload_allow", {}).values():
        for pattern in patterns:
            re.compile(pattern)
    return pack


def read_doc(target_id, topic="INDEX", root=TARGETS):
    return (
        root / identifier(target_id) / "docs" / (identifier(topic) + ".md")
    ).read_text()


def dependencies(pack):
    return (
        ROOT / os.getenv("AKO_DEPS_ROOT", pack["toolchain"]["dependencies"])
    ).resolve()


def load_workload(workload_id):
    path = (
        ROOT / "evaluation/workloads" / identifier(workload_id) / "workload_spec.json"
    )
    return dict(json.loads(path.read_text()), workload_id=workload_id)


def workload_target(target_id, workload_id):
    pack = load_target(target_id)
    if target_id == "ra_cmodel":
        from core.auditor import digest

        if workload_id not in (None, "ame_matmul", "expand_tail"):
            raise ValueError("ra_cmodel supports expand_tail and ame_matmul")
        tc = pack["toolchain"]
        tc["project"] = ROOT.name
        runner = (
            Path(
                os.environ.get("AKO_CMODEL_BUILD", ROOT / "runs/cmodel-build/build")
            ).resolve()
            / "ako-ra-runner"
        )
        tc["simulators"]["cmodel"].update(
            runner=str(runner), sha256=digest(runner) if runner.is_file() else "missing"
        )
        if workload_id == "ame_matmul":
            tc.update(source_files=["matmul.mlir"])
            pack["isa_manifest"]["inputs"] = {"matmul.mlir": ["a", "b"]}
        profile = os.environ.get("AKO_RA_PROFILE", "runtime")
        if profile == "runtime":
            return pack
        if profile not in ("soc1", "soc2", "soc4"):
            raise ValueError("AKO_RA_PROFILE must be runtime, soc1, soc2 or soc4")
        native = workload_id == "ame_matmul"
        harts = int(profile[-1]) if native else 1
        runner = (
            Path(
                os.environ.get("AKO_SOC_BUILD", ROOT / "runs/cmodel-soc/build")
            ).resolve()
            / "ako-soc-runner"
        )
        base = "backends/cmodel/soc/"
        tc.update(
            build=["bash", base + "build.sh"],
            roi_driver=base + "driver.S",
            linker_script=base + "link.ld",
        )
        tc["trusted_sha256"].update(
            json.loads((TARGETS / target_id / "soc/trusted.json").read_text())
        )
        tc["simulators"]["cmodel"] = dict(
            engine="KmhSoc::step",
            profile=profile,
            harts=str(harts),
            runner=str(runner),
            sha256=digest(runner) if runner.is_file() else "missing",
        )
        pack["hardware_spec"]["soc_profile"] = dict(
            mode=profile,
            active_hart_limit=harts,
            ppmu="page 0 CPU awake",
            prepacked=native,
        )
        if native:
            tc["source_dir"] = "targets/ra_cmodel/soc"
            pack["isa_manifest"]["extensions"].append("Ztt-v0.7-signed-i8")
        return pack
    if workload_id == "sf_row":
        from core.auditor import digest

        # Freeze the extra guard trace policy with this workload's target.
        pack["toolchain"]["simulators"]["gem5"].update(
            guard_trace_end_tick="4000000000",
            guard_adapter_sha256=digest(ROOT / "backends/gem5/long_trace.py"),
        )
    if workload_id == "ame_matmul":
        pack["toolchain"].update(source_files=["matmul.mlir"], elf="matmul.elf")
        isa = pack["isa_manifest"]
        isa.update(
            inputs={"matmul.mlir": ["a", "b"]},
            roi_symbols=["ame_matmul"],
            kernel_symbol="ame_matmul",
        )
        isa["allow"].extend(isa["workload_allow"][workload_id])
        pack["hardware_spec"]["compute_units"]["matrix_ame"].update(
            peak_ops_per_cycle=8, work_unit="4x4 i32 MAC, 128 operations per 16 cycles"
        )
    if workload_id == "rmsnorm":
        pack["toolchain"].update(source_files=["rmsnorm.mlir"], elf="rmsnorm.elf")
        isa = pack["isa_manifest"]
        isa.update(
            inputs={"rmsnorm.mlir": ["x", "weight"]},
            roi_symbols=["ame_rmsnorm"],
            kernel_symbol="ame_rmsnorm",
        )
        isa["allow"].append(r"flw|fsw|fmv\.w\.x|fcvt\.s\.l|f(?:div|mul|add|sqrt)\.s")
        pack["hardware_spec"]["compute_units"]["scalar"]["peak_ops_per_cycle"] = None
    return pack
