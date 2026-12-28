import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interfaces.service import invoke


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser()
    commands = parser.add_subparsers(required=True)
    for cmd, tool in (
        ("target-info", "get_target_info"),
        ("search-knowledge", "search_knowledge"),
        ("restore", "restore_run"),
        ("precheck", "precheck_kernel"),
        ("eval", "eval_kernel"),
        ("profile", "query_profile"),
        ("runs", "list_runs"),
    ):
        sub = commands.add_parser(cmd, argument_default=argparse.SUPPRESS)
        sub.set_defaults(tool=tool)
        sub.add_argument("--task", "--task-id", dest="task_id")
        if cmd in ("target-info", "eval", "precheck", "search-knowledge"):
            sub.add_argument("--target", "--target-id", dest="target_id")
        if cmd in ("target-info", "search-knowledge"):
            sub.add_argument("--workload", dest="workload_id")
            sub.add_argument("--include-background", action="store_true")
        if cmd == "target-info":
            sub.add_argument("--topic", dest="doc_topic")
            sub.add_argument("--src", dest="source_path")
            sub.add_argument("--query", help="RA lesson keyword or MLIR operation")
        elif cmd == "search-knowledge":
            sub.add_argument("--query", required=True)
            sub.add_argument("--kind")
            sub.add_argument("--scope")
            sub.add_argument("--dialect")
            sub.add_argument("--top-k", type=int)
        elif cmd == "restore":
            sub.add_argument("--run", dest="run_id")
            sub.add_argument("--dest", dest="dest_path")
        elif cmd == "precheck":
            sub.add_argument(
                "--codegen", action=argparse.BooleanOptionalAction, default=True
            )
            sub.add_argument("--parent", dest="parent_run_id")
            sub.add_argument("--workload", dest="workload_id")
            sub.add_argument("--src", dest="source_path")
        elif cmd == "eval":
            sub.add_argument("--parent", dest="parent_run_id")
            sub.add_argument("--src", "--source-path", dest="source_path")
            sub.add_argument("--workload", "--workload-id", dest="workload_id")
            sub.add_argument("--hypothesis")
            sub.add_argument("--backend")
        elif cmd == "profile":
            sub.add_argument("--json", dest="request_json")
        else:
            sub.add_argument("--limit", type=int)
    try:
        args = vars(parser.parse_args())
        tool = args.pop("tool")
        if "request_json" in args:
            try:
                args["request_json"] = json.loads(args["request_json"])
            except json.JSONDecodeError:
                pass
        result = invoke(tool, args, "cli")
    except ValueError as exc:
        result = {"status": "error", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 1 if result["status"] in ("error", "failed") else 0


if __name__ == "__main__":
    sys.exit(main())
