import json
import shutil

import pytest

from backends.base import (
    BackendCapabilities,
    BuildResult,
    CanonicalMetrics,
    SimRunResult,
    VerifyResult,
)
from backends.cmodel.backend import CModelBackend
from backends.registry import BACKENDS
from core.auditor import audit_disassembly
from core.profiler_service import bounded
from core.target_loader import ROOT, load_target, load_workload
from core.utilization import utilization
from interfaces.service import eval_kernel, query_profile


def disassemble(path):
    manifest = load_target("ame_current")["isa_manifest"]
    marker = "".join(f"100: 0000 {x}\n" for x in manifest["marker"])
    body = "".join(
        marker + f"102: 0000 jalr <{s}>\n" + marker for s in manifest["roi_symbols"]
    )
    body += "".join(f"104 <{s}>:\n104: 0000 ret\n" for s in manifest["roi_symbols"])
    path.write_text(body)
    return manifest, body


def test_reject_corruption(tmp_path):
    path = tmp_path / "kernel.dis"
    manifest, good = disassemble(path)
    for bad in (
        good.replace("rdcycle", "nop", 1),
        good.replace("jalr", "nop", 1),
        good + "106: 0000 ecall\n",
        good + "106: 0000 unknown\n",
    ):
        path.write_text(bad)
        with pytest.raises(ValueError):
            audit_disassembly(path, manifest)


def test_metrics_and_bounds():
    hw = load_target("ame_current")["hardware_spec"]
    m = CanonicalMetrics(29323, 2237, 36780)
    u = utilization(m, hw, load_workload("mapping_small"))
    assert u["effective_compute_util"] == pytest.approx(83 / 29323)
    assert u["roofline_efficiency"] == pytest.approx(1464 / 12.8 / 29323)
    assert u["mem_bw_util"] == pytest.approx(36780 / 12.8 / 29323)
    assert u["hybrid_overlap_ratio"] is None and u["tile_efficiency"] is None
    small = bounded({"status": "ok", "items": ["长" * 20] * 10}, 5, 128)
    assert (
        small["truncated"]
        and len(json.dumps(small, ensure_ascii=False).encode()) <= 128
    )


class MockModel(CModelBackend):
    def capabilities(self):
        return BackendCapabilities(
            ["summary"], ["get_isa_mix", "diff_runs"], {}, "mock"
        )

    def build(self, source_path, target_pack, out_dir):
        elf = out_dir / "demo"
        elf.touch()
        disassemble(out_dir / "kernel.dis")
        return BuildResult(elf, out_dir / "kernel.dis")

    def verify_functional(self, elf_path, workload_spec):
        return VerifyResult(True, 0, 0)

    def run_perf(self, elf_path, workload_spec, trace_level="summary", timeout_s=120):
        return SimRunResult(elf_path.parent, 1)

    def parse_summary_metrics(self, run_artifacts, target_pack):
        return CanonicalMetrics(1000, 20, 2000, {"matrix_ame": 500}, 10, {"custom": 1})


def test_cmodel_contract(monkeypatch, tmp_path):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    assert (
        eval_kernel("m", "mock", "mapping_small", "test", backend="cmodel")["status"]
        == "unsupported"
    )
    monkeypatch.setitem(BACKENDS, "cmodel", MockModel)
    r = eval_kernel("m", "mock", "mapping_small", "test", backend="cmodel")
    assert r["performance"]["utilization"]["tile_efficiency"] == pytest.approx(0.166)
    req = {"run_id": r["run_id"], "action": "get_isa_mix"}
    assert query_profile("m", req)["items"] == [{"name": "custom", "value": 1}]
    req["action"] = "get_stall_breakdown"
    assert query_profile("m", req)["status"] == "unsupported"


@pytest.mark.skipif(
    not (ROOT.parent / "AME_gem5/build/RISCV/gem5.opt").exists(),
    reason="local AME simulator not installed",
)
def test_wrong_output_stops_before_timing(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    base = ROOT.parent / "ame-optimized-kernels/kernels/moe"
    src = tmp_path / "get_fused_mapping.mlir"
    shutil.copyfile(base / src.name, src)
    src.write_text(
        src.read_text().replace(
            "%minus1 = arith.constant -1", "%minus1 = arith.constant -2"
        )
    )
    r = eval_kernel("negative", str(src), "mapping_small", "deliberate wrong padding")
    assert r["failed_stage"] == "functional", r
    assert r["correctness"]["first_error"] and r["correctness"]["max_abs_err"] > 0
    assert not (tmp_path / "negative" / r["run_id"] / "perf").exists()
