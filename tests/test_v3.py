import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from backends.gem5 import codegen
from core import run_store
from core.auditor import audit_source
from core.target_loader import ROOT, workload_target
from evaluation.ame_codegen_probe import diagnose
from evaluation.benchmark.suite import Suite
from interfaces import service


def test_gate_order_and_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    src = tmp_path / "matmul.mlir"
    good = "func.func @ame_matmul() {\n%a0 = llvm.getelementptr %a[%z]\n%b0 = llvm.getelementptr %b[%z]\n%x = ame.mls.rm %m, %a0\n}"
    monkeypatch.setattr(
        service,
        "verify_mlir",
        lambda path, *_: {
            "pass": True,
            "stage": "mlir_verify",
            "source_sha256": {path.name: path.read_text()},
        },
    )
    calls = []

    def compile_stub(*args, **kwargs):
        calls.append(1)
        return b"ame_matmul:\n mgettyp a1,m1\n mss.1r m1,a2\n mls.1r m2,a2\n", False

    monkeypatch.setattr(service, "assembly", compile_stub)

    def precheck(**kwargs):
        return service.precheck_kernel("trial", str(src), **kwargs)

    src.write_text(good + "\n%p = llvm.inttoptr %other : i64 to !llvm.ptr")
    bad = precheck()
    assert (
        bad["diagnostic"]["kind"] == "source_audit"
        and ":6: prohibited llvm.inttoptr" in bad["reason"]
    )
    src.write_text(good)
    assert precheck(codegen=False)["pass"] and not calls
    for i in (1, 2):
        src.write_text(good + f"\n// change {i}")
        result = precheck(parent_run_id="base")
        assert result["pass"] and result["codegen_probe"]["status"] == "warning"
        d = result["diagnostic"]
        assert d["parent_run_id"] == "base" and d["consecutive_hits"] == i
        assert result["budget_status"]["effective_evals_used"] == 0
        assert result["budget_status"]["syntax_retries_used"] == 0
    assert "Restore" in d["next_action"] and "Gate 2" in d["next_action"]
    schema = Draft202012Validator(run_store.read(ROOT / "core/trajectory.schema.json"))
    for line in (tmp_path / "trial/trajectory.jsonl").read_text().splitlines():
        row = json.loads(line)
        schema.validate(row)
        schema.validate(dict(row, attempt_kind="ame_register_transfer"))
        schema.validate(
            {k: v for k, v in row.items() if k not in ("attempt_kind", "diagnostic")}
        )
        assert not schema.is_valid(dict(row, diagnostic={"kind": "fake"}))


def test_audit_specific(tmp_path):
    pack = workload_target("ame_current", "ame_matmul")
    path = tmp_path / "matmul.mlir"
    path.write_text(
        "// llvm.inline_asm\n%p = llvm.inttoptr %address0 : i64 to !llvm.ptr\n%x = llvm.inttoptr %bad : i64 to !llvm.ptr"
    )
    with pytest.raises(
        ValueError, match=r"matmul.mlir:3: prohibited llvm.inttoptr.*llvm.getelementptr"
    ):
        audit_source(tmp_path, pack["isa_manifest"])


def test_physical_evidence():
    manifest = workload_target("ame_current", "ame_matmul")["isa_manifest"]
    src = """func.func @ame_matmul() {
%c = ame.asettyp %seed, %dtype
%b = ame.msettyp %seed, %dtype
scf.for %i = %z to %end step %s {
%v = ame.mmulacc.2d %c, %a, %b
}
}"""
    assert not diagnose(src, "ame_matmul:\n COPY %c", manifest)
    (hit,) = diagnose(src, "ame_matmul:\n mss.1r m1,a1\n mls.1r m2,a1", manifest)
    assert hit["advisory_source_refs"] == [
        dict(
            line=5,
            reason="loop_invariant_dest_state_overwritten",
            confidence="advisory",
        )
    ]


def test_cache_binding(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_EVIDENCE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(codegen, "dependencies", lambda pack: tmp_path)
    monkeypatch.setattr(codegen, "version", lambda *args: "compiler-v1")
    monkeypatch.setattr(codegen, "compile_asm", lambda *args: b"asm")
    pack = workload_target("ame_current", "ame_matmul")
    tc = pack["toolchain"]
    for rel in [
        Path(tc["precheck"]).parent / name
        for name in ("buddy-opt", "buddy-llc", "buddy-translate")
    ] + [Path(tc["project"]) / "scripts/env.sh"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).touch()
    src = tmp_path / "matmul.mlir"
    src.write_text("foo")

    def cached(generate=False):
        return codegen.assembly(src, pack, tmp_path, generate=generate)

    assert cached(True) == (b"asm", False) and cached() == (b"asm", True)
    src.write_text("bar")
    assert cached() == (None, False)
    src.write_text("foo")
    pack["isa_manifest"]["allow"].append("extra")
    assert cached() == (None, False)
    pack["isa_manifest"]["allow"].pop()
    next((tmp_path / ".codegen-cache").iterdir()).write_bytes(b"tampered")
    assert cached() == (None, False)


def test_boundaries():
    suite = Suite("ame_matmul")
    assert all(
        f"tiles_{n}_{kind}" in suite.ids("boundary")
        for n in (7, 8, 9)
        for kind in ("random", "diagonal")
    )
    assert suite.plan["compare"] == "exact_all_defined_bytes"


def test_profile_respects_actual_parent(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    pack = workload_target("ame_current", "ame_matmul")
    for name, cycles, fetch, parent in [
        ("first", 100, 200, None),
        ("parent", 80, 100, "first"),
        ("trial", 81, 120, "parent"),
    ]:
        root = tmp_path / "test" / name
        root.mkdir(parents=True)
        run_store.save(root / "target.json", pack)
        run_store.save(
            root / "summary.json",
            dict(
                run_id=name,
                status="ok",
                backend="gem5",
                workload_id="ame_matmul",
                target_id="ame_current",
                config_sha256="fixed",
                parent_run_id=parent,
                performance=dict(roi_cycles=cycles),
            ),
        )
        run_store.save(
            root / "metrics.json",
            dict(roi_cycles=cycles, ifetch_bytes=fetch, inst_counts={"MemRead": 2}),
        )
    for requested, expected in [(None, 1), ("first", -19)]:
        result = service.query_profile(
            "test", dict(action="diff_runs", run_id="trial", base_run_id=requested)
        )
        assert result["cycles_delta"] == expected
        assert result["vs_direct_parent"]["cycles_delta"] == 1
        assert result["vs_initial_baseline"]["cycles_delta"] == -19
        assert result["diagnostic"]["kind"] == "perf_regression"
        assert result["causal_counters"]["fetch_bytes"]["delta"] == 20
        assert result["causal_counters"]["committed_branches"] == dict(
            current=None, delta=None
        )
        assert len(result["causal_counters"]) == 10
