import json
import os
import subprocess
import sys

from jsonschema import Draft202012Validator

from core.run_store import read
from core.target_loader import ROOT


def test_transports(tmp_path):
    env = dict(os.environ, AKO_RUNS=str(tmp_path))
    cases = [
        ("list_runs", {"task_id": "t"}, ["runs", "--task", "t"]),
        (
            "eval_kernel",
            {"task_id": "t", "source_path": "x", "workload_id": "w"},
            ["eval", "--task", "t", "--src", "x", "--workload", "w"],
        ),
        (
            "query_profile",
            {"task_id": "t", "request_json": "{"},
            ["profile", "--task", "t", "--json", "{"],
        ),
    ]
    requests = [
        dict(
            jsonrpc="2.0",
            id=i,
            method="tools/call",
            params=dict(name=name, arguments=args),
        )
        for i, (name, args, _) in enumerate(cases)
    ]
    mcp = subprocess.check_output(
        [sys.executable, "interfaces/mcp_server.py"],
        env=env,
        input="\n".join(map(json.dumps, requests)),
        text=True,
    )
    for i, line in enumerate(mcp.splitlines()):
        cli = subprocess.run(
            [sys.executable, "interfaces/cli.py", *cases[i][2]],
            env=env,
            text=True,
            capture_output=True,
        )
        result = json.loads(cli.stdout)
        assert result == json.loads(line)["result"]["structuredContent"]
        assert result["status"] == ("ok" if not i else "error")
    schema = Draft202012Validator(read(ROOT / "core/trajectory.schema.json"))
    rows = [
        json.loads(s)
        for s in (tmp_path / "t/trajectory.jsonl").read_text().splitlines()
    ]
    assert [r["interface_mode"] for r in rows] == ["mcp"] * 3 + ["cli"] * 3
    for row in rows:
        schema.validate(row)


def test_success_transports(tmp_path, monkeypatch):
    import pytest

    from interfaces.service import restore_run

    src = ROOT.parent / "ame-optimized-kernels/kernels/moe/get_fused_mapping.mlir"
    if not (ROOT.parent / "AME_gem5/build/RISCV/gem5.opt").exists():
        pytest.skip("requires local gem5")
    monkeypatch.setenv("AKO_RUNS", str(tmp_path))

    def run(mode):
        task = mode
        env = dict(
            os.environ,
            AKO_CLIENT="integration",
            AKO_MODEL="transport-test",
            AKO_INVOCATION_SOURCE="agent_autonomous"
            if mode == "mcp"
            else "script_replay",
            AKO_EFFECTIVE_EVALS_LIMIT="1",
        )
        results = []

        def call(tool, kwargs, cmd, *flags):
            args = dict(task_id=task, **kwargs)
            if mode == "mcp":
                msg = dict(
                    jsonrpc="2.0",
                    method="tools/call",
                    id=1,
                    params=dict(name=tool, arguments=args),
                )
                raw = subprocess.check_output(
                    [sys.executable, "interfaces/mcp_server.py"],
                    input=json.dumps(msg) + "\n",
                    env=env,
                    text=True,
                )
                result = json.loads(raw)["result"]["structuredContent"]
            else:
                raw = subprocess.check_output(
                    [sys.executable, "interfaces/cli.py", cmd, "--task", task, *flags],
                    env=env,
                    text=True,
                )
                result = json.loads(raw)
            assert result["status"] == "ok", result
            results.append(result)
            return result

        call("get_target_info", {}, "target-info")
        call("precheck_kernel", dict(source_path=str(src)), "precheck", "--src", src)
        r = call(
            "eval_kernel",
            dict(
                source_path=str(src), workload_id="mapping_small", hypothesis="baseline"
            ),
            "eval",
            "--src",
            src,
            "--workload",
            "mapping_small",
            "--hypothesis",
            "baseline",
        )
        assert len(json.dumps(r, separators=(",", ":")).encode()) < 2048
        assert (
            r["performance"]["roi_cycles"] == 29462
            and r["performance"]["instructions"] == 2252
        )
        assert (
            r["traffic_breakdown"]["ifetch_bytes"] == 32896
            and r["inst_counts"]["IntDiv"] == 45
        )
        assert r["budget_status"]["effective_evals_used"] == 1
        req = dict(action="diff_runs", base_run_id=r["run_id"], run_id=r["run_id"])
        d = call(
            "query_profile",
            dict(request_json=req),
            "profile",
            "--json",
            json.dumps(req),
        )
        assert (
            d["cycles_delta"]
            == d["pct_change"]
            == d["inst_counts_delta"]["MemRead"]
            == d["traffic_delta"]["ifetch_bytes"]
            == d["asm_diff"]["reloads_delta"]
            == 0
        )
        call("list_runs", {}, "runs")
        dest = tmp_path / task / "work" / src.name
        dest.parent.mkdir()
        dest.write_bytes(b"broken")
        call(
            "restore_run",
            dict(run_id="best", dest_path=str(dest)),
            "restore",
            "--run",
            "best",
            "--dest",
            dest,
        )
        assert dest.read_bytes() == src.read_bytes()
        rows = [
            json.loads(s)
            for s in (tmp_path / task / "trajectory.jsonl").read_text().splitlines()
        ]
        assert len(rows) == 6 and all(
            x["interface_mode"] == mode
            and x["invocation_source"] == env["AKO_INVOCATION_SOURCE"]
            for x in rows
        )
        assert restore_run(task, "baseline", str(src))["status"] == "error"
        assert restore_run(task, "baseline", str(dest))["status"] == "ok"
        return results

    cli, mcp = run("cli"), run("mcp")
    for a, b in zip(cli, mcp, strict=True):
        for row in (a, b):
            row.pop("elapsed_ms", None)
            row.pop("run_id", None)
            if "performance" in row:
                row["performance"].pop("wall_seconds")
            if "runs" in row:
                row["runs"][0].pop("run_id")
        assert a == b
