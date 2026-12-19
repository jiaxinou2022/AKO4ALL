"""The agent sees only active target operations and short, scoped evidence."""

import json
import re

import yaml
from core import diagnostics
from core.profiler_service import comparison
from core.target_loader import ROOT, TARGETS, load_target, read_doc, workload_target
from interfaces.service import get_target_info


def test_active_target(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    base = load_target("ame_current")["isa_manifest"]
    mat = workload_target("ame_current", "ame_matmul")["isa_manifest"]
    docs = read_doc("ame_current", "ame_isa")
    allowed = {
        line.split("|")[2].strip()
        for line in docs.splitlines()
        if line.startswith("| ame.")
    }
    assert len(allowed) == 12
    assert not any(re.fullmatch(p, "mmulacc.2d") for p in base["allow"])
    for op in allowed:
        assert any(re.fullmatch(p, op) for p in mat["allow"])
        assert not any(re.fullmatch(p, op) for p in mat["deny"])
    content = "\n".join(
        p.read_text() for p in (TARGETS / "ame_current/docs").glob("*.md")
    )
    content += (TARGETS / "ame_current/cards.yaml").read_text()
    for workload in (None, "ame_matmul", "expand_tail"):
        result = get_target_info(workload_id=workload)
        card = result["survival_card"]
        assert len(card) == 3 and len(card["rules"]) == 3 and len(card["examples"]) == 4
        assert len(json.dumps({"survival_card": card}).encode()) <= 600
        if workload == "expand_tail":
            assert "mmulacc.2d" not in card["tied"]
        assert all(
            result["hardware_spec"]["memory_hierarchy"][k]["capacity_bytes"] == 0
            for k in ("L1", "L2")
        )
        content += json.dumps(result)
    assert not re.search(
        r"\b(RVV|DMA|SPM|vset\w*|inttoptr|mgettyp|agettyp|Zve\w*)\b", content, re.I
    )
    for op in re.findall(
        r"\b(?:ame\.[\w.]+|(?:m|a)settyp|m(?!oe\.)\w+\.[\w.]+)", content
    ):
        op = op.rstrip(".")
        if op.startswith("ame.") and op not in allowed:
            op = op[4:]
        assert op in allowed, op


def test_scopes():
    cards = yaml.safe_load((TARGETS / "ame_current/cards.yaml").read_text())
    assert len({c["id"] for c in cards}) == 7
    pitfalls = read_doc("ame_current", "pitfalls")
    for card in cards:
        assert set(card) == {
            "id",
            "scope",
            "trigger",
            "evidence",
            "rule",
            "verify_check",
        }
        assert card["scope"] in ("compiler_lowering", "gem5_minor_only")
        assert any(
            card["id"] in line and "scope: " + card["scope"] in line
            for line in pitfalls.splitlines()
        )
    assert all("scope:" in line for line in pitfalls.splitlines() if line[:1].isdigit())
    assert not diagnostics.cards("card_nocache_fetch_amp", backend="cmodel")
    assert (
        re.sub(r"<!--.*?-->", "", (ROOT / "HINTS.md").read_text(), flags=re.S).strip()
        == "# Hints"
    )
    for path in (ROOT / "knowledge").rglob("*"):
        if path.is_file():
            assert path.suffix.lower() not in (".mhtml", ".zip", ".html")
            assert not re.search(
                r"export_knowledge|BDLv1-mini|riscv\.ztt|ame\.mls\.rm",
                path.read_text(errors="ignore"),
            )


def test_injections(tmp_path):
    finding = dict(
        function="ame_matmul",
        static_counts={"mss.1r": 14, "mls.1r": 14},
        advisory_source_refs=[],
        disallowed=["mgettyp"],
        quick_fix_hint="test",
    )
    d = diagnostics.transfer(finding, "disasm_audit", "raw", "parent", "0x80030044")
    assert [c["id"] for c in d["injected_cards"]] == ["card_xame_hoist_split"]
    (snippet,) = diagnostics.source_error("llvm.inttoptr", None)["injected_cards"]
    assert "llvm.getelementptr" in snippet["rule"] and len(snippet["rule"]) < 190
    assert not diagnostics.source_error("inline_asm", None)["injected_cards"]
    parent = {"run_id": "E16", "performance": {"roi_cycles": 40251}}
    (tmp_path / "E16").mkdir()
    (tmp_path / "E16/metrics.json").write_text(
        '{"roi_cycles":40251,"ifetch_bytes":25472}'
    )
    for fetch in (29248, 25472):
        data = dict(roi_cycles=44043, ifetch_bytes=fetch)
        result = comparison(tmp_path / "E20", {"backend": "gem5"}, data, parent, parent)
        assert result["vs_direct_parent"]["pct_change"] == 9.42
        assert result["diagnostic"]["kind"] == "perf_regression"
        assert [c["id"] for c in result["diagnostic"]["injected_cards"]] == (
            ["card_nocache_fetch_amp"] if fetch > 25472 else []
        )
