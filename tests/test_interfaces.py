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
