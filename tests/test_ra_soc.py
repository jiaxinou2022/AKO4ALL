"""SoC tests use the release simulator when its local binary is present."""

import struct
from pathlib import Path

import pytest

from backends.cmodel.soc.backend import BASE, matrix_packet, partition, unpack
from core.auditor import audit_source, digest
from core.target_loader import ROOT, workload_target
from interfaces.service import eval_kernel, query_profile


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RA_PROFILE", "soc4")
    monkeypatch.setenv("AKO_RUNS", str(tmp_path / "runs"))
    monkeypatch.setenv("AKO_EVIDENCE_DIR", str(tmp_path / "receipts"))


def test_partition():
    for tiles in range(1, 257):
        for limit in (1, 2, 4):
            shards = partition(tiles, limit)
            assert len(shards) == min(tiles, limit)
            assert [i for lo, hi in shards for i in range(lo, hi)] == list(range(tiles))
            assert (
                max(hi - lo for lo, hi in shards) - min(hi - lo for lo, hi in shards)
                <= 1
            )
    with pytest.raises(ValueError):
        partition(16, 3)


def test_ztt_layout():
    values = list(range(-16, 16))
    payload = struct.pack("<Q32i", 1, *values)
    for guard in (False, True):
        pkt = matrix_packet(payload, 4, guard)
        active, size, offset, length, a, b, out, n = struct.unpack_from("<8Q", pkt)
        data = pkt[88:]
        assert active == n == 1
        assert len(data) == size and offset + BASE == out and length == 512
        for r in range(4):
            assert struct.unpack_from("<4b", data, a - BASE + 32 * r) == tuple(
                values[r * 4 : r * 4 + 4]
            )
            assert struct.unpack_from("<4b", data, b - BASE + 32 * r) == tuple(
                values[16 + r :: 4]
            )
        result = bytearray(data[offset : offset + length])
        assert len(unpack(result, guard)) == 64
        result[16] = 0
        with pytest.raises(ValueError, match="inactive"):
            unpack(result, guard)
    with pytest.raises(ValueError, match="contract"):
        matrix_packet(struct.pack("<Q32i", 1, 17, *values[1:]), 4, False)


def test_manifest(tmp_path, monkeypatch):
    pack = workload_target("ra_cmodel", "ame_matmul")
    for f, sha in pack["toolchain"]["trusted_sha256"].items():
        assert digest(ROOT / f) == sha
    source = ROOT / "targets/ra_cmodel/soc"
    audit_source(source, pack["isa_manifest"])
    (tmp_path / "matmul.mlir").write_text(
        (source / "matmul.mlir")
        .read_text()
        .replace("func.call @ako_ztt", "func.call @other")
    )
    with pytest.raises(ValueError, match="native path"):
        audit_source(tmp_path, pack["isa_manifest"])
    monkeypatch.setenv("AKO_RA_PROFILE", "soc8")
    with pytest.raises(ValueError, match="AKO_RA_PROFILE"):
        workload_target("ra_cmodel", "ame_matmul")


def test_native_harts(monkeypatch):
    if not Path(
        workload_target("ra_cmodel", "ame_matmul")["toolchain"]["simulators"]["cmodel"][
            "runner"
        ]
    ).is_file():
        pytest.skip("build SoC runner first")
    src = str(ROOT / "targets/ra_cmodel/soc/matmul.mlir")
    row = eval_kernel("native", src, "ame_matmul", "baseline", "ra_cmodel", "cmodel")
    assert row["status"] == "ok", row.get("reason")
    assert row["next_block_check"]["tiles"] == 33 and row["next_block_check"]["passed"]
    assert row["workload_profile"]["tiles_by_hart"] == [4] * 4
    profile = query_profile(
        "native", dict(action="get_hart_counters", run_id=row["run_id"])
    )
    harts = profile["harts"]
    assert len(harts) == 4
    assert all(
        h["ztt_mma"] == 4 and h["ztt_load"] == 12 and h["ztt_store"] == 4 for h in harts
    )
    assert all(0 < h["ppmu_awake"] <= profile["model_steps"] for h in harts)
    assert sum(h["retired"] for h in harts) == profile["guest_retired"]
    assert profile["spm_transport"]["physical_writes"] > 0
    assert profile["ppmu_rvm_slot64"] is None
    monkeypatch.setenv("AKO_RA_PROFILE", "soc1")
    other = eval_kernel("native", src, "ame_matmul", "baseline", "ra_cmodel", "cmodel")
    assert other["status"] == "error" and "configuration" in other["reason"]


def test_hints_and_issue_groups():
    from core.precheck import hint
    from evaluation.soc_history import issue

    samples = [
        (
            "scf.for %i = %z to %n step %one iter_args(%v = %z : i64)",
            "expected ',' or ')'",
            "iter_args_syntax",
            "iter_args(%v = %z) -> (i64) : i64",
        ),
        (
            "scf.for %i = %z to %n step %one iter_args(%v = %z) -> (i64)",
            "use of value '%i' expects different type",
            "induction_type",
            "Default is index",
        ),
        (
            "scf.while (%i = %z) : i64 -> i64",
            "expected '->' in function type",
            "while_signature",
            "(i64) -> i64",
        ),
        ("arith.cmpi sgt %n, %z : i64", "expected ','", "cmpi_comma", "sgt,"),
        (
            "llvm.load %p {alignment = 1}",
            "attribute 'alignment' cannot be parsed",
            "alignment",
            "<alignment = 1>",
        ),
    ]
    for line, msg, label, guide in samples:
        assert guide in hint("syntax", line, msg)
        assert (
            issue(
                dict(response=dict(errors=[dict(message=msg, snippet_3lines=[line])]))
            )
            == label
        )


def test_second_block_regression(tmp_path):
    pack = workload_target("ra_cmodel", "ame_matmul")
    if not Path(pack["toolchain"]["simulators"]["cmodel"]["runner"]).is_file():
        pytest.skip("build SoC runner first")
    src = ROOT / "candidates/accepted_soc/matmul.mlir"
    good = eval_kernel(
        "packed", str(src), "ame_matmul", "baseline", "ra_cmodel", "cmodel"
    )
    assert good["status"] == "ok" and good["inst_counts"]["ztt_mma"] == 4
    # Reproduce the rejected GLM run's double scaling of the tile index.
    bad = tmp_path / "matmul.mlir"
    bad.write_text(
        src.read_text()
        .replace("constant 128 :", "constant 1024 :")
        .replace("constant 512 :", "constant 4096 :")
    )
    row = eval_kernel(
        "stride", str(bad), "ame_matmul", "baseline", "ra_cmodel", "cmodel"
    )
    assert row["status"] == "failed" and row["failed_stage"] == "functional"
    assert row["performance"] is None and not row["next_block_check"]["passed"]
