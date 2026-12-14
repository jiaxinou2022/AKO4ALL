"""Evaluate declarative, line-based edits from a desktop model. Never execute model text."""

import argparse
import json
import os
from pathlib import Path

from core.run_store import read, runs, save, task_dir
from core.target_loader import dependencies, identifier, load_target
from interfaces.service import invoke

FILES = {
    "mapping_small": "get_fused_mapping.mlir",
    "expand_tail": "expand_to_fused.mlir",
    "sf_row": "expand_to_fused.mlir",
}


def render(source, edits):
    lines = source.splitlines(keepends=True)
    replacements = []
    for begin, end, text in edits:
        if (
            type(begin) is not int
            or type(end) is not int
            or not 1 <= begin <= end <= len(lines)
        ):
            raise ValueError("invalid original line interval")
        if not isinstance(text, str) or len(text) > 12000:
            raise ValueError("invalid replacement")
        replacements.append((begin, end, text.rstrip("\n") + "\n" if text else ""))
    limit = len(lines) + 1
    for begin, end, text in sorted(replacements, reverse=True):
        if end >= limit:
            raise ValueError("overlapping edits including parent")
        lines[begin - 1 : end] = [text]
        limit = begin
    return "".join(lines)


def turn(task, case, group, number, proposal):
    if group not in ("A", "B") or case not in FILES:
        raise ValueError("invalid arm or case")
    if number and (
        not isinstance(proposal, dict)
        or set(proposal) != {"parent", "edits", "hypothesis"}
        or not isinstance(proposal["edits"], list)
        or not isinstance(proposal["hypothesis"], str)
        or not proposal["hypothesis"].strip()
        or len(proposal["hypothesis"]) > 512
    ):
        raise ValueError("invalid proposal")
    os.environ.pop("AKO_PARENT_RUN", None)
    pack = load_target("ame_current")
    tc = pack["toolchain"]
    src = dependencies(pack) / tc["project"] / tc["source_dir"] / FILES[case]
    folder = task_dir(task) / "turns"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / str(number)
    if destination.exists():
        raise ValueError("round already submitted")
    raw = src.read_text()
    edits = []
    if number == 0:
        if list(runs(task)):
            raise ValueError("task already has runs")
        proposal = dict(
            parent=None,
            edits=[],
            hypothesis="Baseline with published candidate and unchanged driver",
        )
    else:
        if not (folder / str(number - 1) / "result.json").is_file():
            raise ValueError("missing previous round")
        parent = proposal["parent"]
        if type(parent) is not int or not 0 <= parent < number or not proposal["edits"]:
            raise ValueError("invalid parent or empty edit")
        base = read(folder / str(parent) / "result.json")
        if (
            base["status"] != "ok"
            or base["workload_id"] != case
            or base["backend"] != ("legacy" if group == "A" else "gem5")
        ):
            raise ValueError("parent must be a verified run of the same arm")
        os.environ["AKO_PARENT_RUN"] = base["run_id"]
        edits = read(folder / str(parent) / "edits.json")
        snapshot = task_dir(task) / base["run_id"] / "source" / src.name
        if render(raw, edits) != snapshot.read_text():
            raise ValueError("parent source changed")
        edits += proposal["edits"]
    candidate = render(raw, edits)
    destination.mkdir()
    save(destination / "proposal.json", proposal)
    save(destination / "edits.json", edits)
    path = destination / src.name
    path.write_text(candidate)
    os.environ.update(
        AKO_GROUP=group,
        AKO_ROUND=str(number),
        AKO_ORIGIN="model" if number else "harness",
    )
    result = invoke(
        "eval_kernel",
        dict(
            task_id=task,
            source_path=str(path),
            workload_id=case,
            hypothesis=proposal["hypothesis"],
            backend="legacy" if group == "A" else "gem5",
        ),
        "cli",
    )
    save(destination / "result.json", result)
    if group == "B" and number and result["status"] == "ok":
        os.environ["AKO_ORIGIN"] = "harness"
        diff = invoke(
            "query_profile",
            dict(
                task_id=task,
                request_json=dict(
                    action="diff_runs",
                    base_run_id=base["run_id"],
                    run_id=result["run_id"],
                ),
            ),
            "cli",
        )
        save(destination / "diff.json", diff)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True, type=identifier)
    parser.add_argument("--case", choices=FILES, required=True)
    parser.add_argument("--group", choices="AB", required=True)
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--proposal", type=Path)
    args = parser.parse_args()
    if args.round < 0 or bool(args.round) != bool(args.proposal):
        parser.error(
            "use round zero for baseline or supply a proposal for later rounds"
        )
    result = turn(
        args.task,
        args.case,
        args.group,
        args.round,
        read(args.proposal) if args.proposal else None,
    )
    if args.group == "A":
        # Model-visible feedback conforms to the legacy interface.
        perf = result.get("performance") or {}
        feedback = dict(
            status=result["status"],
            reason=result.get("reason"),
            roi_cycles=perf.get("roi_cycles"),
            instructions=perf.get("instructions"),
        )
    else:
        feedback = result
    print(json.dumps(feedback, ensure_ascii=False))
    raise SystemExit(result["status"] != "ok")
