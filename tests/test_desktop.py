import json

import pytest

from core.run_store import save
from evaluation.desktop_turn import render
from evaluation.trace_analyzer import analyze


def test_original_line_edits():
    assert render("a\nb\nc\n", [[1, 1, "d\ne"], [3, 3, ""]]) == "d\ne\nb\n"
    for edits in ([[1, 2, ""], [2, 2, "x"]], [[0, 1, "x"]], [[1, 4, "x"]]):
        with pytest.raises(ValueError):
            render("a\nb\nc\n", edits)


def test_parent_and_query_attribution(tmp_path, monkeypatch):
    # Synthetic rows exercise attribution only, not signed simulator evidence.
    monkeypatch.setattr(
        "evaluation.trace_analyzer.status", lambda *_: (True, "unverified", "mock")
    )
    rows = []
    for name, cycles, parent in [
        ("baseline", 100, None),
        ("slow", 150, "baseline"),
        ("last", 120, "baseline"),
    ]:
        folder = tmp_path / name
        (folder / "source").mkdir(parents=True)
        (folder / "source/k.mlir").write_text(name)
        save(folder / "artifacts.json", {})
        save(
            folder / "metrics.json",
            dict(
                roi_cycles=cycles,
                instructions=cycles,
                memory={},
                isa_mix={},
                stalls=None,
                utilization={},
            ),
        )
        perf = dict(
            roi_cycles=cycles,
            utilization=dict(effective_compute_util=0.2, roofline_efficiency=0.3),
        )
        summary = dict(
            backend="mock",
            workload_id="fixed",
            config_sha256="a",
            performance=perf,
            audit={"pass": True},
            compiled=True,
            correctness={"pass": True},
        )
        rows.append(
            dict(
                tool="eval_kernel",
                summary=summary,
                run_id=name,
                status="ok",
                hypothesis="[roi_cycles] reduce cycles",
                parent_run_id=parent,
                origin="model" if parent else "harness",
            )
        )
        if name != "last":
            rows.append(
                dict(
                    tool="query_profile",
                    status="ok",
                    arguments={
                        "request_json": {
                            "action": "diff_runs" if parent else "get_isa_mix"
                        }
                    },
                    origin="harness" if parent else "model",
                )
            )
    (tmp_path / "trajectory.jsonl").write_text(
        "".join(
            json.dumps(dict(row, client="test", interface_mode="cli", model="mock"))
            + "\n"
            for row in rows
        )
    )
    report = analyze(tmp_path)
    assert report["best_run"] == "baseline"
    assert report["history"][-1]["before"] == 100
    assert report["hypothesis_hit_rate"] == 0
    assert report["model_profile_rate"] == 0.5 and report["model_actions"] == {
        "get_isa_mix": 1
    }
