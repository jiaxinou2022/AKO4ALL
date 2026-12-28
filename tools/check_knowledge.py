"""Independently reparse every published fragment. Optional local history replay."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.knowledge import diagnostic_parser as parser
from core.knowledge.index_store import registry, rebuild
from core.target_guidance import syntax_cards
from core.target_loader import ROOT, dependencies, load_target


def replay():
    """Export categories and task counts only. No raw compiler or private source text."""
    total = Counter()
    counts = {}
    pack = load_target("ra_cmodel")
    for task in ("glm54-soc-ztt-c", "glm54-soc-ztt-d", "glm54-soc-expand"):
        root = ROOT / "runs" / task
        workload = "expand_tail" if task.endswith("expand") else "ame_matmul"
        events = map(json.loads, (root / "trajectory.jsonl").read_text().splitlines())
        matched = Counter()
        for row in events:
            if row.get("attempt_kind") == "syntax_retry":
                (card,) = syntax_cards(pack, workload, row["response"])
                matched[card["id"]] += 1
        # The archived log preserves both sides of type conflicts even when
        # old transport responses truncated the compiler message.
        logs = list((root / "precheck").glob("*.log"))
        if len(logs) != sum(matched.values()):
            raise ValueError("missing original error log for " + task)
        for file in logs:
            raw = file.read_text()
            match = parser.LOCATION.search(raw)
            if not match:
                raise ValueError("missing compiler position")
            code = "\n" * (int(match[1]) - 1) + raw.splitlines()[1]
            parsed = parser.parse(raw, code)
            fix = parser.route(parsed, "ra_cmodel")
            if parsed["got_type"]:
                if (parsed["got_type"], parsed["expected_type"]) != (
                    "index",
                    "i64",
                ) or fix["rule"] != parser.TYPE_RULE:
                    raise ValueError("incorrect conversion direction")
                total[fix["conversions"][0]["op"]] += 1
            else:
                if "template" not in fix:
                    raise ValueError("no verified template for " + task)
                total[parsed["op_name"]] += 1
        counts[task] = matched
    if total != {"scf.while": 3, "scf.for": 1, "arith.cmpi": 2, "arith.index_cast": 3}:
        raise ValueError(total)
    return dict(legacy=counts, compiler_routes=total)


def check():
    pack = load_target("ra_cmodel")
    opt = dependencies(pack) / pack["toolchain"]["precheck"]
    summary = Counter()
    coverage = {}
    for op, e in registry().items():
        stats = coverage.setdefault(
            e.dialect, dict(declarations=0, with_examples=0, examples=0)
        )
        stats["declarations"] += 1
        stats["with_examples"] += int(bool(e.minimal_examples))
        for ex in e.minimal_examples:
            code = ex["code"]
            if len(code.splitlines()) > 8 or op not in code:
                raise ValueError("missing or oversized example: " + op)
            subprocess.run(
                [opt, "-", "-o", "/dev/null"],
                input=code.encode(),
                capture_output=True,
                timeout=5,
                check=True,
            )
            stats["examples"] += 1
    for stats in coverage.values():
        summary.update(stats)
    return dict(
        compiler=pack["toolchain"]["precheck"],
        compiler_sha256=sha256(opt.read_bytes()).hexdigest(),
        dialects=coverage,
        total=summary,
        indexed=rebuild()["cards"],
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--history",
        action="store_true",
        help="also require the three original local Qoder trace directories",
    )
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = check()
    if args.history:
        result["replay"] = replay()
    payload = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(payload)
    print(payload)
