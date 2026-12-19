"""The probe must stay advisory and separate from the acceptance path."""

from pathlib import Path
import pytest

from core.target_loader import workload_target
from evaluation.ame_codegen_probe import diagnose, probe


def test_tied_use_hints_require_assembly_evidence():
    manifest = workload_target("ame_current", "ame_matmul")["isa_manifest"]
    src = """func.func @ame_matmul() {
      %a = ame.mls.rm %desc, %p
      %b = ame.mls.rm %desc, %q
      // %c = ame.mls.rm %desc, %p
    }"""
    asm = "ame_matmul:\n  mgettyp t1, m0\n  mss.1r m0, t0\n"
    assert not diagnose(src, asm + " # mls.1r m1, t0\n", manifest)
    assert not diagnose(src, asm + "other:\n  mls.1r m1, t0\n", manifest)
    asm += ".LBB0_2:\n  mls.1r m1, t0\n"
    (card,) = diagnose(src, asm, manifest)
    assert card["possible_tied_uses"] == {"%desc": [2, 3]}
    assert card["asm_line"] == 2
    assert "separate" in card["quick_fix_hint"]
    assert not diagnose(src, asm, {**manifest, "allow": [".*"]})


def test_ame_probe_archive():
    root = Path(__file__).resolve().parents[1] / "runs"
    cases = {
        "9d3f1f13": (1, "iter_args"),
        "80ce388e": (1, "iter_args"),
        "d237dce8": (14, "shared B"),
        "f670681c": (2, "separate"),
        "4c7c8803": (0, ""),
        "bea3db92": (0, ""),
        "c21d9417": (0, ""),
        "18106cc0": (None, ""),
    }
    for suffix, (copies, hint) in cases.items():
        run = next(root.glob("glm54-v2-*/*" + suffix), None)
        if run is None:
            pytest.skip("requires local GLM v2 archives")
        filename = (
            "matmul.mlir"
            if run.parent.name.endswith("-mat")
            else "expand_to_fused.mlir"
        )
        result = probe(run / "source" / filename)
        if copies is None:
            assert result["stage"] == "audit_source"
        elif copies:
            assert result["status"] == "warning"
            (card,) = result["findings"]
            assert (
                card["static_counts"]["mls.1r"]
                == card["static_counts"]["mss.1r"]
                == copies
            )
            assert hint in card["quick_fix_hint"]
        else:
            assert result["status"] == "no_match"
