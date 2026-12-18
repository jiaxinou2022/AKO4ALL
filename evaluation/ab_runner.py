"""Run one external agent turn per budget slot. Each adapter owns its framework."""

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path


def replay(pair_path, out, dry):
    """Rebuild archived edits locally, without a model request."""
    if __package__ in (None, ""):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from core.auditor import digest
    from core.target_loader import dependencies, load_target
    from evaluation.compare_pair import compare
    from evaluation.desktop_turn import FILES, turn

    pair = json.loads(pair_path.read_text())
    case = pair["workload"]
    if case not in FILES:
        raise ValueError("unsupported case")
    pack = load_target("ame_current")
    tc = pack["toolchain"]
    src = dependencies(pack) / tc["project"] / tc["source_dir"]
    if {name: digest(src / name) for name in tc["source_files"]} != pair[
        "source_sha256"
    ]:
        raise ValueError("different starting sources")
    if not dry:
        out.mkdir(parents=True, exist_ok=False)
        os.environ.update(
            AKO_RUNS=str(out.resolve()),
            AKO_MODEL=pair["model"],
            AKO_CLIENT="offline-replay",
            AKO_INVOCATION_SOURCE="script_replay",
        )
    for i in range(pair["rounds"] + 1):
        for group in "AB" if i == 0 or i % 2 else "BA":
            expected = pair[group][i]
            if dry:
                print(
                    json.dumps(dict(group=group, round=i, expected=expected["cycles"]))
                )
                continue
            actual = turn(group, case, group, i, expected["proposal"])
            cycles = (actual.get("performance") or {}).get("roi_cycles")
            if (
                actual["status"],
                "build"
                if actual.get("failed_stage") == "precheck"
                and expected["failed_stage"] == "build"
                else actual.get("failed_stage"),
                cycles,
            ) != (
                expected["status"],
                expected["failed_stage"],
                expected["cycles"],
            ):
                raise ValueError(f"round {group}{i} differs from recorded result")
    if not dry:
        compare("A", "B", out / "reports", accept=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--a", help="legacy per-round command")
    p.add_argument("--b", help="new per-round command")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", default="glm-5.4")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--replay", type=Path, help="pair.json from a previous experiment")
    p.add_argument(
        "--cases",
        nargs="+",
        choices=["mapping_small", "expand_tail", "sf_row"],
        default=["mapping_small", "expand_tail", "sf_row"],
    )
    args = p.parse_args()
    if args.replay:
        if args.a or args.b:
            p.error("replay and live agent commands are exclusive")
        return replay(args.replay, args.out, args.dry_run)
    if not args.a or not args.b:
        p.error("both per-round commands required")
    if min(args.rounds, args.timeout) < 1:
        p.error("positive budgets required")
    if not args.dry_run:
        args.out.mkdir(parents=True, exist_ok=False)
    for case in args.cases:
        for i in range(args.rounds):
            for group in "AB" if i % 2 == 0 else "BA":
                task = f"{args.out.name}-{case}-{group}"
                meta = dict(
                    AKO_TASK=task,
                    AKO_GROUP=group,
                    AKO_WORKLOAD=case,
                    AKO_ROUND=str(i),
                    AKO_MODEL=args.model,
                    AKO_TIMEOUT=str(args.timeout),
                )
                cmd = shlex.split(args.a if group == "A" else args.b)
                if args.dry_run:
                    print(json.dumps(meta))
                    continue
                folder = args.out / case / group
                folder.mkdir(parents=True, exist_ok=True)
                start = time.monotonic()
                with (folder / f"{i}.log").open("wb") as log:
                    proc = subprocess.Popen(
                        cmd,
                        env=dict(os.environ, **meta),
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                    try:
                        code = proc.wait(args.timeout)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
                        code = "timeout"
                with (args.out / "budget.jsonl").open("a") as stream:
                    stream.write(
                        json.dumps(
                            dict(meta, exit=code, wall_s=time.monotonic() - start)
                        )
                        + "\n"
                    )


if __name__ == "__main__":
    main()
