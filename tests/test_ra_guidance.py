"""RA guidance travels through the existing MCP tools and never changes scoring."""

import json
import subprocess

import pytest
import yaml

from core.target_guidance import retrieve, syntax_cards
from core.target_loader import ROOT, TARGETS, dependencies, workload_target
from evaluation.trace_analyzer import public_trace
from interfaces.mcp_server import handle
from interfaces.service import get_target_info, precheck_kernel


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("AKO_RA_PROFILE", "soc4")
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))


def test_scoped_history(monkeypatch):
    def ids(workload, **options):
        result = get_target_info("ra_cmodel", workload_id=workload, **options)
        return [c["id"] for c in result["retrieved_cards"]]

    for mode in ("soc1", "soc2", "soc4"):
        monkeypatch.setenv("AKO_RA_PROFILE", mode)
        assert ids("ame_matmul") == ["ztt_batch", "ztt_stride"]
        assert ids("ame_matmul", doc_topic="experience") == [
            "ztt_batch",
            "ztt_stride",
        ] + ([] if mode == "soc1" else ["hart_scaling"])
        assert ids("expand_tail") == ["rvv_overlap", "rvv_short"]
        assert ids("expand_tail", query="短行退化") == ["rvv_short"]
        assert ids("expand_tail", query="ztt") == []
    monkeypatch.setenv("AKO_RA_PROFILE", "runtime")
    assert ids("ame_matmul") == ["scalar_b"]
    assert ids("expand_tail") == ["rvv_runtime"]
    assert ids("ame_matmul", query="ppmU") == []
    assert "retrieved_cards" not in get_target_info("ame_current")
    assert get_target_info("ra_cmodel", query="x" * 161)["status"] == "error"


def test_mcp_lookup_and_public_trace(tmp_path):
    args = dict(
        target_id="ra_cmodel",
        workload_id="expand_tail",
        task_id="lookup",
        query="iter_args private_query_text",
    )
    msg = dict(
        id=1, method="tools/call", params=dict(name="get_target_info", arguments=args)
    )
    result = handle(msg)["result"]["structuredContent"]
    (card,) = result["retrieved_cards"]
    assert card["id"] == "for_state" and "-> (i64) : i64" in card["example"]
    out = tmp_path / "export.jsonl"
    public_trace(tmp_path / "lookup", out)
    assert json.loads(out.read_text())["retrieved_card_ids"] == ["for_state"]
    assert "private_query_text" not in out.read_text()


def test_historical_diagnostics():
    pack = workload_target("ra_cmodel", "expand_tail")
    for line, message, wanted in [
        (
            "scf.while (%t = %z) : i64 {",
            "expected builtin.function type",
            "while_signature",
        ),
        (
            "scf.while (%t = %z) : (i64) {",
            "expected '->' in function type",
            "while_signature",
        ),
        ("arith.cmpi sgt %rem, %z : i64", "expected ','", "cmpi_comma"),
        (
            "scf.for %i = %z to %n step %one iter_args(%m = %mf : i32",
            "expected ',' or ')'",
            "for_state",
        ),
        (
            "scf.for %r = %z to %rows step %one i",
            "use of value '%r' expects different t",
            "for_state",
        ),
        (
            "llvm.load %px {alignment = 1",
            "attribute 'alignment' cannot be parse",
            "alignment",
        ),
        ("arith.addi %x, %y : i32", "expects different type", None),
    ]:
        verified = dict(errors=[dict(snippet_3lines=[line], message=message)])
        cards = syntax_cards(pack, "expand_tail", verified)
        assert [c["id"] for c in cards] == ([wanted] if wanted else [])


def test_examples_and_evidence():
    rows = yaml.safe_load((TARGETS / "ra_cmodel/cards.yaml").read_text())
    assert len({r["id"] for r in rows}) == len(rows)
    pack = workload_target("ra_cmodel", "expand_tail")
    tool = dependencies(pack) / pack["toolchain"]["precheck"]
    examples = []
    for row in rows:
        if "evidence" in row:
            assert (
                ROOT / "evaluation/reports" / row["evidence"].split("#")[0]
            ).is_file()
        else:
            (card,) = retrieve(pack, "expand_tail", query=row["keys"][0])
            assert card["id"] == row["id"]
            examples.append(card["example"])
    if not tool.is_file():
        pytest.skip("Buddy required")
    for example in examples:
        src = (
            """module {
          func.func @probe(%n: i64, %p: !llvm.ptr) {
            %z = arith.constant 0 : i64
            %one = arith.constant 1 : i64
        """
            + example
            + "\n return\n }\n}"
        )
        subprocess.run([tool, "-", "-o", "/dev/null"], input=src.encode(), check=True)


def test_live_parser_injection(tmp_path):
    pack = workload_target("ra_cmodel", "expand_tail")
    if not (dependencies(pack) / pack["toolchain"]["precheck"]).exists():
        pytest.skip("Buddy required")
    src = tmp_path / "expand_to_fused.mlir"
    source = (TARGETS / "ra_cmodel/kernels" / src.name).read_text()
    src.write_text(source.replace("cmpi slt,", "cmpi slt"))
    args = dict(target_id="ra_cmodel", workload_id="expand_tail", codegen=False)
    result = precheck_kernel("bad", str(src), **args)
    (card,) = result["diagnostic"]["injected_cards"]
    assert card["id"] == "cmpi_comma" and "sgt," in card["example"]
    assert result["budget_status"]["effective_evals_used"] == 0
    assert len(json.dumps(result).encode()) < 1400
    src.write_text(source)
    assert precheck_kernel("bad", str(src), **args)["pass"]
