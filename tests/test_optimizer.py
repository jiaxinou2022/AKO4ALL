import pytest

from backends.base import CanonicalMetrics
from backends.gem5.trace_parser import hotspots
from core.asm_analyzer import analyze, asm_diff
from core.target_loader import ROOT, load_target, load_workload
from core.utilization import utilization
from interfaces.service import eval_kernel, precheck_kernel

SRC = ROOT.parent / "ame-optimized-kernels/kernels/moe/get_fused_mapping.mlir"


def test_asm_diff_and_hits(tmp_path):
    asm = tmp_path / "kernel.s"
    dis = tmp_path / "kernel.dis"
    asm.write_text("ame_test:\n addi sp, sp, -320\n.LBB0_44:\n ld t4, 8(s0)\n")
    dis.write_text(
        "8000 <ame_test>:\n8000: 7129 addi sp, sp, -0x140\n8002: 00843e83 ld t4, 0x8(s0)\n"
    )
    a = analyze([asm], dis, ["ame_test"])
    asm.write_text(asm.read_text() + " ld s4, 120(s1) # 8-byte Folded Reload\n")
    dis.write_text(dis.read_text() + "8006: 0784ba03 ld s4, 0x78(s1)\n")
    b = analyze([asm], dis, ["ame_test"])
    d = asm_diff(a, b)
    assert (
        a["summary"]["code_size_bytes"] == 6
        and a["summary"]["stack_frame_bytes"] == 320
    )
    assert d["code_size_bytes_delta"] == 4 and d["reloads_delta"] == 1
    (site,) = d["new_stack_reloads_top_k"]
    assert site["pc"] == "0x8006" and site["label"] == ".LBB0_44"
    rows = hotspots(
        [dict(pc=site["pc"], cycle=i, op="ld") for i in range(39)], dis, {site["pc"]}
    )
    assert rows[0]["execution_count"] == 39 and rows[0]["is_stack_reload"]
    assert rows[0]["disassembly"] == "ld s4, 0x78(s1)"


def test_ifetch():
    hw = load_target("ame_current")["hardware_spec"]
    spec = load_workload("mapping_small")
    metrics = CanonicalMetrics(29323, 2237, 36780, ifetch_share=32576 / 36780)
    u = utilization(metrics, hw, spec)
    assert (
        u["bound_type"] == "ifetch_and_latency_bound"
        and "88.6%" in u["bottleneck_hint"]
    )
    assert u["roofline_basis"] == "theoretical_data_only"
    metrics.memory_bytes = 300000
    assert utilization(metrics, hw, spec)["bound_type"] == "memory_bound"


@pytest.mark.skipif(not SRC.exists(), reason="needs Buddy MLIR samples")
def test_precheck_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    f = tmp_path / SRC.name
    text = SRC.read_text()
    f.write_text(text.rstrip()[:-1])
    r = precheck_kernel("demo", str(f))
    assert not r["pass"] and r["stage"] == "brace_check" and r["errors"][0]["line"] == 6
    assert r["elapsed_ms"] < 2000 and r["budget_status"]["effective_evals_used"] == 0
    bad = text.replace("step %c1 : i64 {", "step %c1 : i32 {", 1)
    assert bad != text
    line = next(
        i
        for i, (a, b) in enumerate(zip(text.splitlines(), bad.splitlines()), 1)
        if a != b
    )
    f.write_text(bad)
    r = precheck_kernel("demo", str(f))
    assert not r["pass"] and r["stage"] == "mlir_verify" and r["elapsed_ms"] < 2000
    assert (
        r["errors"][0]["line"] == line + 1
        and r["errors"][0]["note"]["line"] == line
        and r["errors"][0]["col"] > 0
    )
    assert r["budget_status"]["effective_evals_used"] == 0
    result = eval_kernel("demo", str(f), "mapping_small", "type conflict")
    assert (
        result["failed_stage"] == "precheck"
        and result["attempt_kind"] == "syntax_retry"
    )
    assert not (tmp_path / "demo" / result["run_id"] / "build").exists()
    f.write_text(text)
    ok = precheck_kernel("demo", str(f))
    assert ok["pass"] and ok["budget_status"]["syntax_retries_used"] == 3
    assert ok["budget_status"]["effective_evals_used"] == 0
    f.write_text("[")
    for i in range(5):
        assert precheck_kernel("demo", str(f))["attempt_kind"] == "syntax_retry"
    assert precheck_kernel("demo", str(f))["status"] == "error"
    assert len((tmp_path / "demo/trajectory.jsonl").read_text().splitlines()) == 10


def test_audit_requires_matching_agent_calls(tmp_path):
    from core.auditor import digest
    from evaluation.trace_analyzer import audit_loop

    rows = []

    def log(tool, **fields):
        rows.append(
            dict(
                tool=tool,
                interface_mode="mcp",
                status="ok",
                invocation_source="agent_autonomous",
                client="qoder",
                **fields,
            )
        )

    log("get_target_info")
    for run, parent in [("base", None), ("candidate", "base")]:
        source = tmp_path / run / "source/kernel.mlir"
        source.parent.mkdir(parents=True)
        source.write_text(run)
        args = dict(source_path="kernel.mlir")
        log(
            "precheck_kernel",
            arguments=args,
            response=dict(source_sha256={source.name: digest(source)}),
        )
        log("eval_kernel", arguments=args, run_id=run, parent_run_id=parent, summary={})
    log(
        "query_profile",
        arguments=dict(
            request_json=dict(
                action="diff_runs", base_run_id="base", run_id="candidate"
            )
        ),
        response={"cycles_delta": -10},
    )

    def audit():
        return audit_loop(
            rows, tmp_path, [dict(run_id="candidate", target_decreased=True)]
        )["autonomy_check"]

    assert audit()["complete_loop"] and audit()["hypothesis_profile_hit_rate"] == 1
    rows[-1]["invocation_source"] = "script_replay"
    assert audit()["agent_profiles"] == 0 and not audit()["complete_loop"]
    rows[-1]["invocation_source"] = "agent_autonomous"
    rows[-1]["arguments"]["request_json"]["base_run_id"] = "wrong"
    assert audit()["parent_diff_rate"] == 0
    source.write_text("changed")
    assert audit()["precheck_usage_rate"] == 0.5


def test_budget_enforced(tmp_path, monkeypatch):
    from core.run_store import task_dir

    monkeypatch.setenv("AKO_RUNS", str(tmp_path))
    monkeypatch.setenv("AKO_EFFECTIVE_EVALS_LIMIT", "1")
    folder = task_dir("limited")
    folder.mkdir()
    (folder / "trajectory.jsonl").write_text(
        '{"tool":"eval_kernel","attempt_kind":"effective_perf_eval"}\n'
    )
    r = eval_kernel("limited", "unused", "mapping_small", "no remaining budget")
    assert r["status"] == "error" and r["budget_status"]["effective_evals_used"] == 1
    assert not list(folder.glob("*/summary.json"))
