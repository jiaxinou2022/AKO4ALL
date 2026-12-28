"""Exercise the configured launcher including the Windows -> WSL round trip."""

import json
import os
import subprocess

from setup_agent import ROOT, server_config


def check():
    path = ROOT / ".qoder/settings.local.json"
    config = (
        json.loads(path.read_text())["mcpServers"]["ako_sim"]
        if path.exists()
        else server_config("qoder")
    )
    messages = [
        (
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="ako-selftest", version="1"),
            ),
        ),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        (
            "tools/call",
            dict(name="get_target_info", arguments={"task_id": "bridge-check"}),
        ),
        (
            "tools/call",
            dict(
                name="precheck_kernel",
                arguments=dict(
                    task_id="bridge-check",
                    source_path="../ame-optimized-kernels/kernels/moe/get_fused_mapping.mlir",
                ),
            ),
        ),
    ]
    payload = ""
    for i, (method, params) in enumerate(messages):
        req = dict(jsonrpc="2.0", method=method, params=params)
        if i != 1:
            req["id"] = i
        payload += json.dumps(req) + "\n"
    raw = subprocess.check_output(
        [config["command"], *config["args"]],
        cwd=ROOT,
        env=dict(os.environ, **config["env"]),
        input=payload.encode(),
        timeout=30,
    )
    replies = {r["id"]: r["result"] for r in map(json.loads, raw.decode().splitlines())}
    names = {x["name"] for x in replies[2]["tools"]}
    assert names == {
        "get_target_info",
        "search_knowledge",
        "eval_kernel",
        "precheck_kernel",
        "restore_run",
        "list_runs",
        "query_profile",
    }
    assert replies[0]["serverInfo"]["name"] == "ako-sim"
    assert replies[3]["structuredContent"]["status"] == "ok"
    pre = replies[4]["structuredContent"]
    assert pre["pass"], pre
    print(
        json.dumps(
            dict(
                command=config["command"],
                tools=sorted(names),
                precheck_ms=pre["elapsed_ms"],
                status="ok",
            )
        )
    )


if __name__ == "__main__":
    check()
