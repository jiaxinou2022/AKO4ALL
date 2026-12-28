"""Routing, provenance and source-backed regeneration checks for the manual."""

import json

import pytest

from tools.doc_pipeline import chunk_to_cards as chunks


def test_signatures_skip_examples_and_keep_operands():
    rows = [
        dict(text="msettilem a0, a1", page=49),
        dict(text="汇编助记符：", page=49),
        dict(text="```\nmsettilem rd, rs1\n```", page=49),
        dict(text="指令写法", page=38),
        dict(text="v.arrive.eventid x0 （eventId 编码在立即数中）", page=38),
    ]
    assert chunks.signatures(rows) == {
        "msettilem": ("rd, rs1", 49),
        "v.arrive.eventid": ("x0", 38),
    }
    with pytest.raises(ValueError, match="duplicate"):
        chunks.signatures(rows + rows)


def test_common_requires_both_targets():
    scalar = next(e for e in chunks.INSTRUCTIONS if e.key == "scalar")
    policies = {t: dict(allow=[".*"], deny=[]) for t in ("ra_cmodel", "ame_current")}
    assert chunks.route(scalar, policies, set())[0] == "common"
    policies["ame_current"]["deny"].append("ld")
    assert chunks.route(scalar, policies, set())[0] == "cmodel"
    policies["ra_cmodel"]["deny"].append("ld")
    assert chunks.route(scalar, policies, set())[0] == chunks.ARCHIVE


def test_manual_audit():
    root = chunks.ROOT
    audit = json.loads(
        (root / "evaluation/reports/knowledge/routing_audit.json").read_text()
    )
    ids = [e["id"] for e in audit["entities"]]
    assert len(ids) == len(set(ids)) == sum(audit["counts"].values())
    assert audit["signature_count"] == 53
    assert [
        p for r in audit["coverage"] for p in range(r["pages"][0], r["pages"][1] + 1)
    ] == list(range(1, 168))
    conflicts = {item["field"]: item for item in audit["conflicts"]}
    assert conflicts["SPM.capacity_bytes"]["manual"] == 256 * 1024
    assert conflicts["SPM.capacity_bytes"]["model"] == 2 * 1024 * 1024
    for dimension in "mkn":
        difference = conflicts[f"msettile{dimension}.funct7[31:25]"]
        assert (difference["manual"], difference["model"]) == ("0x6b", "0x53")
    for target, path in chunks.OUTPUTS.items():
        for line in (root / "targets" / path).read_text().splitlines():
            card = chunks.Card.from_dict(json.loads(line))
            assert card.target == target and card.id in ids
            if card.scope == "isa_semantics":
                assert {
                    "mnemonics",
                    "operands",
                    "binding",
                    "read_only",
                    "shape",
                    "state",
                } <= set(card.details)


def test_rebuild_manual_if_normalized(tmp_path):
    source = chunks.ROOT / "build/knowledge_norm/blocks.jsonl"
    if not source.is_file():
        pytest.skip("local normalized manual absent")
    cards, report = chunks.build(source, chunks.ROOT / "targets")
    chunks.write_cards(tmp_path, cards)
    for filename in chunks.OUTPUTS.values():
        assert (tmp_path / filename).read_bytes() == (
            chunks.ROOT / "targets" / filename
        ).read_bytes()
    expected = json.loads(
        (chunks.ROOT / "evaluation/reports/knowledge/routing_audit.json").read_text()
    )
    assert report["entities"] == expected["entities"]
    with pytest.raises(ValueError, match="no longer matches"):
        chunks.extract(chunks.MECHANISMS[0], [], {}, {}, set())
