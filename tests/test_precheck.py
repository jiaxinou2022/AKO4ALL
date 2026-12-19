import json
import pytest
from core.target_loader import ROOT
from interfaces.service import precheck_kernel

pytestmark = pytest.mark.skipif(
    not (ROOT.parent / "toolchains/buddy-0.1.7/bin/buddy-opt").exists(),
    reason="Buddy required",
)


def test_archive_and_card(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    path = tmp_path / "get_fused_mapping.mlir"
    card = (ROOT / "targets/ame_current/docs/mlir_idioms.md").read_text()
    assert len(card.encode()) < 2000
    code = card.split("\x60\x60\x60mlir\n")[1].split("\x60\x60\x60")[0]
    path.write_text(code)
    assert precheck_kernel("doc", str(path))["pass"]
    for kind, text, line in [
        ("unclosed_brace", code.rstrip()[:-1], 1),
        ("ssa_redefined", code.replace("scf.for %i =", "scf.for %n ="), 10),
        (
            "yield_type_mismatch",
            code.replace(
                "%next, %total : !llvm.ptr, i64", "%next, %limit : !llvm.ptr, i32"
            ),
            10,
        ),
        (
            "type_mismatch",
            code.replace("%n : index to i64", "%n : i32 to i64 //" + "a" * 5000),
            3,
        ),
    ]:
        path.write_text(text)
        result = precheck_kernel("doc", str(path))
        err = result["errors"][0]
        assert err["error_kind"] == kind and err["line"] == line and err["col"] > 0
        assert err["snippet_3lines"] and err["quick_fix_hint"]
        assert len(json.dumps(result).encode()) < 1200
    logs = list((tmp_path / "doc/precheck").glob("*.log"))
    assert len(logs) == 4 and max(p.stat().st_size for p in logs) > 5000
