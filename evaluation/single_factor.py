"""Run two independent loop changes against an existing mapping_small baseline."""

import json
import subprocess
import sys
from pathlib import Path

from core.run_store import eligible, read, save, task_dir
from evaluation.desktop_turn import render


def variants(source):
    original = "          %rows = scf.for %row = %c0 to %c4 step %c1"
    assert source.count(original) == 1
    limit = source.replace(
        original,
        """          %left = arith.subi %experts, %base : i64
          %limit = arith.minui %left, %c16 : i64
          %rounded_rows = arith.addi %limit, %c3 : i64
          %needed = arith.divui %rounded_rows, %c4 : i64
          %rows = scf.for %row = %c0 to %needed step %c1""",
    )
    pair = read(Path(__file__).parent / "reports/glm54/pair.json")
    branch = render(source, pair["B"][3]["proposal"]["edits"])
    return [
        (
            "limit",
            limit,
            "[committed_insts] skip two empty rows and eight column checks by shrinking the row bound, expect >30 fewer instructions",
        ),
        (
            "branch",
            branch,
            "[MemRead] conditional skip avoids eight column checks but register pressure may add >39 loads",
        ),
    ]


def run(task):
    def cli(command, *args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "interfaces.cli", command, "--task", task, *args]
            )
        )

    root = task_dir(task)
    (base,) = eligible(task)
    assert base["workload_id"] == "mapping_small"
    name = "get_fused_mapping.mlir"
    source = (root / base["run_id"] / "source" / name).read_text()
    for tag, text, hypothesis in variants(source):
        path = root / "work" / tag / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)
        cli("precheck", "--src", path)
        result = cli(
            "eval",
            "--src",
            path,
            "--hypothesis",
            hypothesis,
            "--parent",
            base["run_id"],
            "--workload",
            "mapping_small",
        )
        diff = cli(
            "profile",
            "--json",
            json.dumps(
                dict(
                    action="diff_runs",
                    run_id=result["run_id"],
                    base_run_id=base["run_id"],
                    top_k=15,
                    max_bytes=16000,
                )
            ),
        )
        save(root / (tag + ".json"), diff)
        print(
            tag,
            result["run_id"],
            result["performance"]["roi_cycles"],
            diff["cycles_delta"],
            diff["inst_counts_delta"],
            diff["traffic_delta"],
            result["asm_summary"],
        )


if __name__ == "__main__":
    run(sys.argv[1])
