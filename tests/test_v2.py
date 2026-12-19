import json
import pytest
import yaml
from backends.gem5.backend import Gem5Backend, MAPPING
from backends.gem5.trace_parser import parse_stats
from core.asm_analyzer import analyze, compare_asm
from core.feedback import feedback, perf_shape_profile
from core.target_loader import ROOT, load_target
from core.utilization import utilization
from evaluation.benchmark.suite import Suite
from evaluation.trace_analyzer import diagnostic_rates


def test_decisions_and_labels(tmp_path):
    asm, dis = tmp_path / "x.s", tmp_path / "x.dis"
    dis.write_text("8000 <x>:\n8000: 0001 nop\n")

    def meta(n, op="a0"):
        asm.write_text(
            f"x:\n .file {n}\n.LBB0_{n}:\n .loc 1 {n}\n addi {op},a0,1 # {n}\n bnez a0,.LBB0_{n}\n"
        )
        return analyze([asm], dis, ["x"])

    a, b, c = meta(3), meta(33), meta(33, "a1")
    assert (
        compare_asm(a, b)["asm_changed"] is False and compare_asm(a, c)["asm_changed"]
    )

    def row(m, t):
        return dict(
            run_id="base",
            normalized_asm_hash=m["normalized_asm_hash"],
            performance={"roi_cycles": t},
        )

    base = row(a, 100)
    for t, m, h in [
        (100, b, "noop_asm_unchanged"),
        (106, c, "regressed_consider_restore"),
        (96, c, "within_noise_floor"),
        (95, c, "new_trial_best"),
    ]:
        r = feedback(row(m, t), [base], base, {"measurement_noise_floor_cycles": 4})
        assert r["decision_hint"] == h and len(json.dumps(r["vs_parent"])) < 600
        if t == 106:
            assert r["restore_target"] == "base"
            regression = r
    rows = [
        dict(tool="eval_kernel", status="ok", summary=s)
        for s in [{}, dict(vs_parent={"asm_changed": False}), regression]
    ]
    rows[-1].update(interface_mode="mcp", invocation_source="agent_autonomous")
    rows.append(
        dict(
            tool="restore_run",
            status="ok",
            run_id="base",
            interface_mode="mcp",
            invocation_source="agent_autonomous",
        )
    )
    d = diagnostic_rates(rows)
    assert (
        d["noop_eval_count"]
        == d["auto_parent_diff_coverage"]
        == d["regression_response_rate"]
        == 1
    )


def test_perf_profile():
    p = perf_shape_profile(Suite("expand_tail"))
    assert p["row_bytes"] == 63 and p["is_even"] is False and p["mod_8"] == 7
    assert perf_shape_profile(Suite("mapping_small"))["experts"] == 5
    for w in ("expand_tail", "mapping_small", "sf_row", "ame_matmul"):
        assert "holdout" not in json.dumps(perf_shape_profile(Suite(w)))


def test_config_drift(tmp_path):
    sim = Gem5Backend(load_target("ame_current"))
    sim.deps = tmp_path
    sim.config["config"] = "changed.py"
    (tmp_path / "changed.py").write_text("# different formatting")
    with pytest.raises(ValueError, match="configuration changed"):
        sim._config(tmp_path, tmp_path, True)


@pytest.mark.parametrize("extended", [False, True])
def test_counters(tmp_path, extended):
    fields = dict(
        fetch_starved_cycles=20,
        mem_wait_cycles=10,
        ame_busy_cycles=40,
        dep_stall_cycles=15,
        ame_overlap_cycles=4,
    )
    template = yaml.safe_load(
        (ROOT / "backends/cmodel/counter_mapping.yaml").read_text()
    )
    assert all(template[k] is None for k in fields)
    p = tmp_path / "stats"

    def block(i):
        s = f"Begin Simulation Statistics\nsystem.cpu.numCycles {100 * i}\n"
        if extended:
            s += "".join(f"{MAPPING[k]} {v * i}\n" for k, v in fields.items())
        return s

    p.write_text("".join(map(block, range(5))))
    m = parse_stats(p, MAPPING, [("first", 100, 2), ("second", 100, 3)])
    u = utilization(
        m,
        load_target("ame_current")["hardware_spec"],
        dict(primary_unit="matrix_ame", effective_ops=40, min_memory_bytes=80),
    )
    if extended:
        assert (
            sum(m.stalls.values()) == 200 and m.stalls["other_or_active_cycles"] == 30
        )
        assert (
            u["unit_active_ratio"]["matrix_ame"] == 0.4
            and u["tile_efficiency"] == 0.5
            and u["hybrid_overlap_ratio"] == 0.04
        )
    else:
        assert m.stalls is u["tile_efficiency"] is u["hybrid_overlap_ratio"] is None


def test_release_bundle(tmp_path):
    from core.auditor import digest
    from evaluation.benchmark.publish import aggregate, bind_bundle
    from evaluation.benchmark.suite import sha

    rows = []
    for name, cycles in [("x", 50), ("y", 103)]:
        src = tmp_path / (name + ".mlir")
        src.write_text(name)
        files = {"source/" + src.name: digest(src)}
        rows.append(
            dict(
                source=sha(files),
                source_files=files,
                workload=name,
                baseline=100,
                cycles=cycles,
                target="ame_current",
                backend="gem5",
                input={"origin": "synthetic"},
            )
        )
    report = aggregate(bind_bundle(rows, tmp_path))["synthetic"]
    assert not report["passed"] and report["geomean"] == pytest.approx(
        (2 * 100 / 103) ** 0.5
    )
    src.write_text("other")
    with pytest.raises(ValueError, match="differs"):
        bind_bundle(rows, tmp_path)


def test_two_roi_guard_trace(monkeypatch):
    from backends.registry import get_backend
    from core.target_loader import workload_target

    monkeypatch.setattr(Gem5Backend, "_simulate", lambda self, *args: args[-2])
    sim = get_backend("gem5", workload_target("ame_current", "sf_row"))
    debug = ["--debug-start=1", "--debug-end=500000000", "--debug-flags=MemoryAccess"]
    assert "--debug-end=4000000000" in sim._simulate(None, {}, None, 60, True, debug)
    assert sim._simulate(None, {}, None, 60, False, debug) == debug


@pytest.mark.skipif(
    not (ROOT.parent / "AME_gem5/build/RISCV/gem5.opt").exists(),
    reason="requires AME simulator",
)
def test_real_rename_and_inline_diff(tmp_path, monkeypatch):
    from interfaces.service import eval_kernel, precheck_kernel, query_profile

    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    original = ROOT / "evaluation/workloads/ame_matmul/matmul.mlir"
    source = tmp_path / original.name
    parent = None
    for name in ("%tiles", "%tile_count"):
        source.write_text(original.read_text().replace("%tiles", name))
        assert precheck_kernel("rename", str(source))["pass"]
        result = eval_kernel(
            "rename",
            str(source),
            "ame_matmul",
            "baseline" if not parent else "[committed_insts] rename, expected change 0",
            parent_run_id=parent,
        )
        assert result["status"] == "ok", result
        assert len(json.dumps(result).encode()) < 2500
        if parent:
            assert (
                result["vs_parent"]["parent_run_id"]
                == result["vs_best"]["run_id"]
                == parent
            )
            assert result["decision_hint"] == "noop_asm_unchanged"
            assert result["vs_parent"]["asm_changed"] is False
            assert result["vs_parent"]["cycles_delta"] == 0
            assert len(json.dumps(result["vs_parent"]).encode()) < 600
            req = dict(action="diff_runs", run_id=result["run_id"], base_run_id=parent)
            assert query_profile("rename", req)["asm_diff"]["asm_changed"] is False
            req = dict(action="get_stall_breakdown", run_id=result["run_id"])
            stalls = query_profile("rename", req)
            if stalls["status"] == "ok":
                assert sum(v["ratio"] for v in stalls["items"]) == pytest.approx(1.0)
            else:
                assert stalls["status"] == "unsupported"
        else:
            assert result["workload_profile"]["tiles"] == 16
            parent = result["run_id"]
