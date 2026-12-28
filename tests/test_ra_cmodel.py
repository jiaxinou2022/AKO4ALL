import json
import struct
from pathlib import Path

import pytest

from backends.cmodel.backend import request
from core.auditor import audit_disassembly, digest
from core.target_loader import ROOT, workload_target
from evaluation.benchmark.suite import Suite
from evaluation.workloads import matmul, moe
from interfaces.service import eval_kernel, get_target_info, query_profile


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path / "runs"))
    monkeypatch.setenv("AKO_EVIDENCE_DIR", str(tmp_path / "proofs"))


def test_target():
    info = get_target_info(target_id="ra_cmodel")
    assert set(info["contracts"]) == {"ame_matmul", "expand_tail"}
    assert "survival_card" not in info
    with pytest.raises(ValueError):
        workload_target("ra_cmodel", "sf_row")
    pack = workload_target("ra_cmodel", "ame_matmul")
    assert pack["isa_manifest"]["inputs"] == {"matmul.mlir": ["a", "b"]}
    for path, sha in pack["toolchain"]["trusted_sha256"].items():
        assert digest(ROOT / path) == sha


@pytest.mark.parametrize(
    "name,provider,argument,skip",
    [("expand_tail", moe, 3, 32), ("ame_matmul", matmul, 2, 0)],
)
def test_spm_layout(name, provider, argument, skip):
    spec = Suite(name).spec
    payload, expected = provider.generate(spec, 73)
    for guard in (False, True):
        packet = request(spec, payload, guard)
        header = struct.unpack_from("<10Q", packet)
        size, start, length = header[-3:]
        assert all(p % 64 == 0 for p in header[: argument + 1])
        assert header[argument] == 0x10000000 + start
        assert size == len(packet) - 80 and start + length < size
        assert length == len(expected) - skip
        assert set(packet[80 + start : 80 + start + length]) == {
            0x5A if guard else 0xA5
        }


def test_vector_contract(tmp_path):
    manifest = workload_target("ra_cmodel", "expand_tail")["isa_manifest"]
    dis = tmp_path / "kernel.dis"
    dis.write_text(" c000000: 00000000  vsetivli zero, 4, e64, m1, ta, ma")
    with pytest.raises(ValueError, match="e64"):
        audit_disassembly(dis, manifest)
    dis.write_text("")
    (tmp_path / "source").mkdir()
    source = tmp_path / "source/expand_to_fused.mlir"
    source.write_text("%v = llvm.load %p : !llvm.ptr -> vector<16xi8>")
    with pytest.raises(ValueError, match="alignment"):
        audit_disassembly(dis, manifest)
    source.write_text("%v = llvm.load %p <alignment = 1> : !llvm.ptr -> vector<16xi8>")
    (tmp_path / "build").mkdir()
    (tmp_path / "build/kernel.ll").write_text("%v = load <16 x i8>, ptr %p, align 16")
    with pytest.raises(ValueError, match="alignment"):
        audit_disassembly(dis, manifest)


def test_real_runner(tmp_path):
    pack = workload_target("ra_cmodel", "ame_matmul")
    if not Path(pack["toolchain"]["simulators"]["cmodel"]["runner"]).is_file():
        pytest.skip("build RA runner to execute ELF")
    path = tmp_path / "matmul.mlir"
    source = (ROOT / "targets/ra_cmodel/kernels/matmul.mlir").read_text()
    path.write_text(source)

    def run(task):
        return eval_kernel(
            task, str(path), "ame_matmul", "baseline", "ra_cmodel", "cmodel"
        )

    row = run("real")
    assert row["status"] == "ok"
    perf = row["performance"]
    folder = tmp_path / "runs/real" / row["run_id"]
    raw = json.loads((folder / "perf/model.json").read_text())
    assert perf["model_steps"] == sum(raw["pc_step_samples"].values()) > 0
    assert perf["instructions"] == raw["guest_retired"] > 0
    profile = query_profile(
        "real", {"run_id": row["run_id"], "action": "get_hotspot_pcs", "top_k": 2}
    )
    assert len(profile["rows"]) == 2
    # A correct answer plus one write outside the output must still fail.
    path.write_text(
        source.replace(
            "return %z",
            """%end = arith.muli %rows, %four : i64
    %bad = llvm.getelementptr %out[%end] : (!llvm.ptr, i64) -> !llvm.ptr, i32
    llvm.store %zero, %bad : i32, !llvm.ptr
    return %z""",
        )
    )
    bad = run("bad")
    assert bad["failed_stage"] == "functional"
    assert "guard changed" in bad["reason"]
