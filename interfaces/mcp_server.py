"""Newline-delimited MCP stdio. No simulator logic lives here."""

import inspect
import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interfaces.service import TOOLS, invoke


def describe(name, fn):
    params = inspect.signature(fn).parameters
    kinds = {
        "codegen": "boolean",
        "include_background": "boolean",
        "limit": "integer",
        "top_k": "integer",
        "request_json": "object",
    }
    props = {k: {"type": kinds.get(k, "string")} for k in params}
    required = [k for k, v in params.items() if v.default is inspect.Parameter.empty]
    return dict(
        name=name,
        description=fn.__doc__ or name.replace("_", " "),
        inputSchema=dict(
            type="object",
            properties=props,
            required=required,
            additionalProperties=False,
        ),
    )


def handle(msg):
    result = {"jsonrpc": "2.0", "id": msg.get("id")}
    if "id" not in msg:
        return None
    method = msg.get("method")
    params = msg.get("params", {})
    if method == "initialize":
        client = params.get("clientInfo", {}).get("name", "unknown")
        os.environ["AKO_MCP_PEER"] = client
        if client == "ako-selftest":
            os.environ.update(
                AKO_INVOCATION_SOURCE="script_replay",
                AKO_CLIENT="selftest",
                AKO_MODEL="unspecified",
                AKO_ORIGIN="harness",
            )
        version = params.get("protocolVersion")
        result["result"] = dict(
            protocolVersion=version
            if version in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
            else "2025-06-18",
            capabilities={"tools": {}},
            serverInfo={"name": "ako-sim", "version": "1"},
        )
    elif method == "ping":
        result["result"] = {}
    elif method == "tools/list":
        result["result"] = {"tools": [describe(k, v) for k, v in TOOLS.items()]}
    elif method == "tools/call":
        data = invoke(params["name"], params.get("arguments", {}), "mcp")
        result["result"] = dict(
            content=[
                {
                    "type": "text",
                    "text": json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                }
            ],
            structuredContent=data,
            isError=data["status"] in ("error", "failed"),
        )
    else:
        result["error"] = {"code": -32601, "message": "unknown method"}
    return result


if __name__ == "__main__":
    for line in sys.stdin:
        try:
            response = handle(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            response = dict(
                jsonrpc="2.0", id=None, error=dict(code=-32700, message=str(exc))
            )
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
