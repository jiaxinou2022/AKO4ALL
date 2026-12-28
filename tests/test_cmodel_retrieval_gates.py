"""Replay the previous study through the real service and SQLite index."""

import json
import subprocess

import pytest

from core.knowledge.index_store import rebuild, search_knowledge as lookup
from core.knowledge.context import TaskRetrievalContext
from core.target_loader import ROOT, dependencies, workload_target
from interfaces.service import get_target_info, search_knowledge


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    monkeypatch.setenv("AKO_RA_PROFILE", "soc4")


def bind(task, workload):
    result = get_target_info("ra_cmodel", task_id=task, workload_id=workload)
    assert result["status"] == "ok"
    return [card["id"] for card in result["retrieved_cards"]]


def ids(result):
    return [c["id"] for c in result["matches"]]


def test_real_queries():
    for i in [1, 4, 5, 8]:
        past = json.loads(
            (ROOT / f"evaluation/reports/glm54_rag/glm54-rag-{i}.json").read_text()
        )
        task = f"replay-{i}"
        if i == 5:
            assert get_target_info("ra_cmodel", task_id=task)["status"] == "ok"
        else:
            bind(task, past["workload"])
        for call in past["search"]:
            reply = search_knowledge(call["query"], task_id=task, kind=call["kind"])
            assert ids(reply)
            if i % 2:
                assert set(ids(reply)) <= {"ztt_batch", "ztt_stride", "hart_scaling"}
            else:
                assert all(
                    not (set(c["required_units"]) & {"ztt", "multicore"})
                    for c in reply["matches"]
                )
                if "extractelt" in call["query"]:
                    assert ids(reply) == ["vector.extract", "llvm.extractelement"]


def test_bound_task_and_modes(monkeypatch):
    assert bind("tiles", "ame_matmul") == ["ztt_batch", "ztt_stride"]
    for query in ("ame_matmul", "矩阵优化", "复用 B"):
        matches = ids(search_knowledge(query, task_id="tiles"))
        assert matches[0] in {"ztt_batch", "ztt_stride", "hart_scaling"}
        assert "scalar_b" not in matches
    assert (
        search_knowledge("matmul", task_id="tiles", target_id="ame_current")["status"]
        == "error"
    )
    assert (
        get_target_info(task_id="tiles", workload_id="expand_tail")["status"] == "error"
    )
    monkeypatch.setenv("AKO_RA_PROFILE", "runtime")
    assert search_knowledge("复用 B", task_id="tiles")["status"] == "error"
    assert bind("runtime", "ame_matmul") == ["scalar_b"]
    for query in ("矩阵优化", "复用 B"):
        assert ids(search_knowledge(query, task_id="runtime"))[0] == "scalar_b"


def test_unbound_catalog_still_filters_modes(monkeypatch):
    for q in ("ame_matmul", "矩阵优化", "复用 B"):
        assert "scalar_b" not in ids(search_knowledge(q, target_id="ra_cmodel"))
    assert "rvv_runtime" not in ids(lookup("展开向量访存", target="cmodel"))
    monkeypatch.setenv("AKO_RA_PROFILE", "runtime")
    assert ids(lookup("ame_matmul", target="ra_cmodel")) == ["scalar_b"]
    assert "bdl_ztt_tiles" not in ids(
        lookup("msettilek", kind="hardware", target="cmodel")
    )


def test_subset_and_background():
    assert bind("expand", "expand_tail") == ["rvv_overlap", "rvv_short"]
    result = search_knowledge("展开向量访存", task_id="expand")
    assert len(result["matches"]) == 3
    assert all(
        set(c["required_units"]) <= {"rvv", "memory", "scalar"}
        for c in result["matches"]
    )
    for flag in (False, True):
        q = "SPM bank 冲突" if not flag else "bdl_spm_banks"
        c = search_knowledge(q, task_id="expand", include_background=flag)["matches"][0]
        assert c["id"] == "bdl_spm_banks" and c["body"].startswith("[BACKGROUND_ONLY")
    assert "bdl_spm_banks" not in ids(
        search_knowledge("bdl_spm_banks", task_id="expand")
    )
    for q in ("bdl_ztt_load", "ztt memory", "tlb", "bdl_matrix_tlb", "zz_unknown"):
        r = search_knowledge(q, task_id="expand", include_background=True, top_k=10)
        assert "bdl_ztt_load" not in ids(r) + r["suggested_terms"]
        assert not any("ztt" in c["required_units"] for c in r["matches"])
    ctx = TaskRetrievalContext(
        "cmodel",
        "soc",
        frozenset({"scalar", "ztt", "memory", "multicore", "ppmu"}),
        "ame_matmul",
    )
    assert (
        ids(lookup("bdl_ztt_load", context=ctx, include_background=True))[0]
        == "bdl_ztt_load"
    )
    assert not ids(lookup("vector.load", context=ctx))


def test_op_short_circuit():
    bind("expand", "expand_tail")
    pack = workload_target("ra_cmodel", "expand_tail")
    opt = dependencies(pack) / pack["toolchain"]["precheck"]
    for q in (" vector.extractelt ", "scf.while", "vector.load", "vector.extrct"):
        r = search_knowledge(q, task_id="expand")
        if q.strip() == "vector.extractelt":
            assert r["status"] == "invalid_or_deprecated_op_name"
            assert ids(r) == ["vector.extract", "llvm.extractelement"]
        elif q == "vector.extrct":
            assert r["status"] == "op_not_found_in_dialect"
            assert len(ids(r)) == 3 and all(op.startswith("vector.") for op in ids(r))
        else:
            assert ids(r) == [q]
        for card in r["matches"]:
            assert card["assembly_format"]
            subprocess.run(
                [opt, "-", "-o", "/dev/null"],
                input=card["minimal_example"],
                text=True,
                check=True,
            )
    assert not ids(search_knowledge("vector.extractelt", target_id="ame_current"))
    assert not ids(search_knowledge("ame.mmulacc.2d", task_id="expand"))


@pytest.mark.parametrize(
    "key,bad",
    [
        ("execution_modes", ["mixed"]),
        ("required_units", ["fake"]),
        ("actionable_in_current_ir", 1),
        ("workload_aliases", "expand"),
    ],
)
def test_index_rejects_incomplete_or_invalid(tmp_path, key, bad):
    src = tmp_path / "cmodel/cards_generated/bdl.jsonl"
    src.parent.mkdir(parents=True)
    sample = json.loads(
        (ROOT / "targets/cmodel/cards_generated/bdl.jsonl").read_text().splitlines()[0]
    )
    sample.pop(key)
    for data in (sample, {**sample, key: bad}):
        src.write_text(json.dumps(data))
        with pytest.raises(ValueError):
            rebuild(tmp_path / "index.db", tmp_path)
