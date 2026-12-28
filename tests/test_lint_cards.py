"""Boundary tests for generated documentation and index admission."""

import json
import subprocess
import sys

from core.knowledge.schema import Card
from core.target_loader import ROOT
from tools.doc_pipeline.lint_cards import isolation_errors, lint, structure_errors


def card(**updates):
    values = dict(
        id="example",
        target="common",
        scope="isa_semantics",
        kind="hardware",
        dialects=[],
        ops=["add"],
        isa_exts=["RV64IM"],
        aliases=["加法"],
        title="Integer operation",
        body="整数指令示例。" * 20,
        wrong_right_snippet="",
        source_ref="manual.pdf#p21-22",
        verified_by="doc_unverified",
    )
    return Card(**{**values, **updates})


def test_isolation():
    assert not isolation_errors(card())
    allowed = card(
        target="gem5_minor",
        ops=["ame.mmov.m.a", "ame.acquire"],
        dialects=["ame"],
        isa_exts=["Ztt-0.6"],
        body='No L1/L2. !llvm.target<"riscv.ztt.matrix", i32, 4, 4>.',
    )
    assert not isolation_errors(allowed)
    assert not isolation_errors(
        card(
            kind="syntax",
            scope="compiler_lowering",
            body="func.func @v() { %v = arith.constant 1 : i32\n func.return }",
            dialects=["func", "arith"],
            ops=["func.func", "arith.constant"],
        )
    )
    assert not isolation_errors(card(target="cmodel", body="SPM bank 0."))
    for change in (
        {"body": "支持ＳＰＭ存储。"},
        {"aliases": ["RVV"]},
        {"details": {"control": "DMA_engine"}},
        {"details": {"mnemonics": "add bogus"}},
        {"body": "读写 vadd.vv。"},
        {"body": "矩阵指令 ame.mfake。"},
        {"body": "未支持的 msettilem 操作。"},
        {"body": "禁止的 rdtime。"},
        {"isa_exts": ["Ztt-0.7"]},
        {"ops": ["gpu.launch"]},
        {"ops": ["ame.mmov.m.a"]},
        {"dialects": ["xtame"]},
        {"wrong_right_snippet": "wfi"},
        {"title": "L2 Cache 256 KiB"},
        {"body": "支持一级缓存。"},
        {"body": "int_div_op_lat=5."},
        {"body": "矩阵延迟为3周期。"},
        {"body": "DRAM bandwidth: 99 B/cycle."},
        {"body": "时钟500MHz。"},
    ):
        assert isolation_errors(card(**change)), change
    assert isolation_errors(card(target="gem5_minor", ops=["ame.mfake"]))


def test_markdown():
    table = "| Key | Value |\n|---|---|\n| a | b\\|c |"
    assert not list(structure_errors("参数表：\n" + table + "\n\n~~~asm\na|b\n~~~"))
    for broken in (
        "~~~asm\nadd",
        table + "\n| one |",
        "句子没写完",
        "句子没写完\n\n结尾。",
    ):
        assert list(structure_errors(broken)), broken


def test_audit_and_cli_status(tmp_path):
    folder = tmp_path / "common/cards_generated"
    folder.mkdir(parents=True)
    src = folder / "manual.jsonl"
    src.write_text(json.dumps(card(source_ref="manual.pdf#p2,5-7,21-22").to_dict()))
    assert lint(tmp_path, pages={"manual.pdf": 22})["passed"]
    assert not lint(tmp_path, pages={"manual.pdf": 21})["passed"]
    cards = [
        card(),
        card(id="another"),
        card(id="long", body="长" * 501 + "。"),
        card(id="tiny", body="短。"),
        card(id="unsafe", body="bad\x01data."),
        card(id="orphan", parent_id="unknown"),
        card(id="archive", target="unimplemented_archive"),
        card(id="nosource", source_ref="manual.pdf"),
    ]
    src.write_text("\n".join(json.dumps(c.to_dict()) for c in cards) + "\n{}")
    output = tmp_path / "lint.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/doc_pipeline/lint_cards.py"),
            "--targets",
            str(tmp_path),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    errors = "\n".join(json.loads(output.read_text())["errors"])
    for issue in (
        "merge near-duplicates",
        "500 tokens",
        "95%",
        "unclean search_text",
        "parent",
        "target conflicts",
        "missing source anchor",
        "schema",
    ):
        assert issue in errors
