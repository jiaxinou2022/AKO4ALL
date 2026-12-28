"""Held-out malformed programs sent to the installed compiler, not log fixtures."""

import json
import subprocess

import pytest

from core.knowledge import diagnostic_parser as parser
from core.knowledge.index_store import rebuild, registry, search_knowledge
from core.knowledge.schema import count_tokens
from core.target_loader import dependencies, load_target
from interfaces.service import get_target_info, precheck_kernel
from interfaces.mcp_server import handle

PACK = load_target("ra_cmodel")
OPT = dependencies(PACK) / PACK["toolchain"]["precheck"]
compiler = pytest.mark.skipif(not OPT.exists(), reason="local Buddy required")


def verify(code):
    subprocess.run(
        [OPT, "-", "-o", "/dev/null"],
        input=code.encode(),
        check=True,
        capture_output=True,
    )


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path / "runs"))
    monkeypatch.setenv("AKO_RA_PROFILE", "soc4")


@compiler
@pytest.mark.parametrize(
    "op,body,args",
    [
        ("scf.if", "scf.if { scf.yield }", ""),
        ("arith.addi", "%v = arith.addi %x %y : i32", "%x:i32,%y:i32"),
        ("arith.select", "%v = arith.select %a, %b %c : i32", "%a:i1,%b:i32,%c:i32"),
        ("memref.load", "%v = memref.load %m : memref<4xi32>", "%m:memref<4xi32>"),
        ("llvm.icmp", '%v = llvm.icmp "ne" %x %y : i32', "%x:i32,%y:i32"),
        ("ame.msettyp", "%v = ame.msettyp %a %x : (!m,i64) -> !m", "%a:!m,%x:i64"),
        (
            "ame.mmulacc.2d",
            "%v = ame.mmulacc.2d %d, %a %a : (!acc,!m,!m) -> !acc",
            "%d:!acc,%a:!m",
        ),
    ],
)
def test_unseen_op(tmp_path, op, body, args):
    ame = op.startswith("ame.")
    aliases = (
        '!m = !llvm.target<"riscv.ztt.matrix", i32, 4, 4>\n!acc = !llvm.target<"riscv.ztt.acc", i32, 4, 4>\n'
        if ame
        else ""
    )
    path = tmp_path / "matmul.mlir"
    path.write_text(aliases + f"func.func @bad({args}) {{\n{body}\nreturn\n}}")
    result = precheck_kernel(
        "heldout",
        str(path),
        "ame_current" if ame else "ra_cmodel",
        codegen=False,
        workload_id="ame_matmul",
    )
    err = result["errors"][0]
    assert err["op_name"] == op and err["line"] == (4 if ame else 2)
    assert err["template"] == registry()[op].minimal_examples[0]["code"]
    assert len(err["template"].splitlines()) <= 8
    verify(err["template"])


@compiler
@pytest.mark.parametrize(
    "got,expected,op",
    [
        ("index", "i64", "arith.index_cast"),
        ("i32", "i64", "arith.extsi"),
        ("i64", "i32", "arith.trunci"),
        ("i64", "i1", "arith.cmpi"),
        (
            '!llvm.target<"riscv.ztt.acc", i32, 4, 4>',
            '!llvm.target<"riscv.ztt.matrix", i32, 4, 4>',
            "ame.mmov.m.a",
        ),
    ],
)
def test_direction_and_compilable_conversion(tmp_path, got, expected, op):
    arg = f"%v:{got}, %dst:{expected}, %zero:{got}"
    name = "ame.msettyp" if op.startswith("ame") else "arith.addi"
    use = (
        f"%r = arith.addi %v, %dst : {expected}"
        if name == "arith.addi"
        else f"%r = ame.msettyp %v, %n : ({expected}, i64) -> {expected}"
    )
    path = tmp_path / "matmul.mlir"
    path.write_text(f"func.func @bad({arg}, %n:i64) {{\n{use}\nreturn\n}}")
    result = precheck_kernel(
        "heldout", str(path), "ame_current", codegen=False, workload_id="ame_matmul"
    )
    error = result["errors"][0]
    assert error["got_type"] == got and error["expected_type"] == expected
    assert error["quick_fix_hint"] == parser.TYPE_RULE
    assert op in str(error["conversions"])
    for example in error["conversions"].values():
        verify(f"func.func @fix({arg}) {{\n{example}\nreturn\n}}")


def test_alias_typo_filter_and_rerank():
    for alias in ("scf_idioms", "loop_syntax", "while_syntax"):
        ids = [c["id"] for c in search_knowledge(alias, kind="syntax")["matches"]]
        assert {"scf.for", "scf.while"} <= set(ids)
    for typo, correct in (("scf_whil", "scf.while"), ("ame_mulac", "ame.mmulacc.2d")):
        result = search_knowledge(typo)
        assert result["mode"] == "fallback" and len(result["suggested_terms"]) == 5
        assert result["matches"][0]["id"] == correct
    result = search_knowledge(
        "ame_mulac",
        target="cmodel",
        kind="syntax",
        dialect="arith",
        rerank_fn=lambda q, rows: reversed(rows),
    )
    assert result["matches"] and all(
        "arith" in c["dialects"] for c in result["matches"]
    )
    assert not any(s.startswith("ame.") for s in result["suggested_terms"])
    assert get_target_info("ra_cmodel", doc_topic="scf_whil")["knowledge"]["matches"]
    assert not parser.conversions(
        '!llvm.target<"riscv.ztt.acc", i32, 4, 4>',
        '!llvm.target<"riscv.ztt.matrix", i32, 4, 4>',
        "ra_cmodel",
    )


def test_incremental_and_isolated(tmp_path):
    folder = tmp_path / "targets/cmodel/cards_generated"
    folder.mkdir(parents=True)
    opts = dict(db=tmp_path / "probe.db", root=tmp_path / "targets")
    path = folder / "probe.json"
    card = dict(
        id="only_chip_zz",
        execution_modes=["common"],
        required_units=[],
        actionable_in_current_ir=True,
        workload_aliases=[],
        title="uniquephrase",
        body="SPM",
        kind="hardware",
        scope="cmodel_only",
        target="cmodel",
        dialects=[],
        ops=[],
        isa_exts=[],
        aliases=[],
        wrong_right_snippet="",
        source_ref="fixture#L1",
        verified_by="doc_unverified",
    )
    path.write_text(json.dumps(card))
    assert rebuild(**opts)["changed"] == 2
    assert rebuild(**opts)["changed"] == 0
    assert search_knowledge("uniquephrase", target="cmodel", **opts)["matches"] == [
        dict(card, parent_id=None, details={})
    ]
    for target in ("ame_current", "gem5_minor"):
        assert "only_chip_zz" not in json.dumps(
            search_knowledge("uniquephrase", target=target, **opts)
        )
    path.write_text(json.dumps(dict(card, target="common", scope="isa_semantics")))
    with pytest.raises(ValueError, match="misrouted"):
        rebuild(**opts)
    path.unlink()
    assert rebuild(**opts)["changed"] == 1
    assert not search_knowledge(
        "uniquephrase", target="cmodel", kind="hardware", **opts
    )["matches"]


def test_mcp_and_first_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RA_PROFILE", "soc4")
    result = handle(
        dict(
            id=5,
            method="tools/call",
            params=dict(
                name="search_knowledge",
                arguments=dict(
                    target_id="ra_cmodel", query="msettilek", kind="hardware", top_k=1
                ),
            ),
        )
    )
    assert result["result"]["structuredContent"]["matches"][0]["id"] == "bdl_ztt_tiles"
    src = tmp_path / "simple.mlir"
    src.write_text(
        "func.func @simple() {\n %v = arith.constant 1 : i32 // scf.for\n return\n}"
    )
    for t in ("ra_cmodel", "ame_current"):
        reply = get_target_info(t, source_path=str(src), workload_id="ame_matmul")
        assert set(reply["dialect_rules"]) == {"func", "arith"}
        assert "survival_card" not in reply
        keys = ("dialect_rules", "top_pitfalls", "retrieved_cards", "survival_card")
        assert (
            count_tokens(
                json.dumps(
                    {k: reply[k] for k in keys if k in reply}, ensure_ascii=False
                )
            )
            <= 600
        )


def test_fallback_and_explicit_filters():
    unknown = parser.parse("x.mlir:1:2: error: scf_whil", "scf_whil")
    result = parser.route(unknown, "ra_cmodel")
    assert result["suggested_terms"][0] == "scf.while"
    assert len(result["related"]) == 2
    rows = search_knowledge(
        "bank", kind="hardware", scope="memory_hierarchy", target="ra_cmodel"
    )
    assert rows["matches"][0]["id"] == "bdl_spm_banks"
    assert all(c["scope"] == "memory_hierarchy" for c in rows["matches"])
    gem5 = search_knowledge("bdl_spm_banks", target="ame_current")
    assert "bdl_spm_banks" not in json.dumps(gem5)
    assert "bdl_spm_banks" not in json.dumps(
        get_target_info("ame_current", doc_topic="bdl_spm_banks")
    )


@compiler
def test_remaining_cast_examples():
    for got, expected in [
        ("i32", "index"),
        ("i64", "index"),
        ("index", "i32"),
        ("i64", "!llvm.ptr"),
    ]:
        (edge,) = parser.conversions(got, expected, "ra_cmodel")
        verify(
            f"func.func @fix(%v:{got}, %base:!llvm.ptr) {{\n{edge['example']}\nreturn\n}}"
        )
