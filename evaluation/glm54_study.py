"""Optional MCP response ablation for the eight named GLM-5.4 runs only.

Run from the repository root. All compilers, budgets, evidence and grading stay
in the normal service. Only the information visible to the solver varies.
"""

from functools import wraps
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interfaces import service, mcp_server

ARMS = {
    "glm54-rag-" + str(i): (i in (1, 4, 5, 8), i in (1, 3, 6, 8)) for i in range(1, 9)
}


def masked(name, fn):
    @wraps(fn)
    def call(**args):
        task = args.get("task_id")
        if task not in ARMS:
            return fn(**args)
        retrieval, diagnosis = ARMS[task]
        if not retrieval and (
            name == "search_knowledge"
            or (
                name == "get_target_info"
                and (args.get("query") or args.get("doc_topic"))
            )
        ):
            return dict(
                status="error", reason="Optional retrieval disabled in this trial"
            )
        reply = fn(**args)
        if name == "get_target_info":
            if not retrieval:
                for key in ("retrieved_cards", "knowledge", "dialect_rules"):
                    reply.pop(key, None)
            reply["study"] = dict(retrieval=retrieval, diagnosis=diagnosis)
        if name == "precheck_kernel" and not reply.get("pass") and not diagnosis:
            reply.pop("diagnostic", None)
            if reply.get("errors"):
                # Copy the actual compiler message and location from the archived
                # log while this task is locked. No generated fix or example.
                logs = service.run_store.task_dir(task) / "precheck"
                log = max(logs.glob("*.log"), key=lambda p: p.stat().st_mtime_ns)
                reply["errors"] = [
                    dict(file=reply["errors"][0]["file"], raw=log.read_text()[:550])
                ]
        return reply

    return call


def serve():
    for name in ("get_target_info", "search_knowledge", "precheck_kernel"):
        service.TOOLS[name] = masked(name, service.TOOLS[name])
    for line in sys.stdin:
        try:
            response = mcp_server.handle(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            response = dict(
                jsonrpc="2.0", id=None, error=dict(code=-32700, message=str(exc))
            )
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    serve()
