"""Replay public v2 sources and archived kernels without modifying their runs."""

import json
import tempfile
from dataclasses import asdict
from pathlib import Path
from subprocess import TimeoutExpired

from backends.gem5.backend import Gem5Backend
from core.auditor import digest
from core.target_loader import ROOT, workload_target
from evaluation.benchmark.suite import Suite


def boundaries():
    suite = Suite("ame_matmul")
    sim = Gem5Backend(workload_target("ame_current", "ame_matmul"))
    results = {}
    for label, suffix in (
        ("M22", "c21d9417"),
        ("b_only", "38c3377f"),
        ("M24", "ba0c33db"),
    ):
        (elf,) = (ROOT / "runs").glob(f"*/*{suffix}/build/matmul.elf")
        rows = results[label] = {}
        for key in suite.ids("boundary") + ["fast_0"]:
            _, spec, seed = suite.cases[key]
            if spec["shapes"][0] not in (7, 8, 9, 16):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                try:
                    check = sim._simulate(elf, spec, folder, 12, atomic=True, seed=seed)
                    result = asdict(check)
                    result["bytes"] = (folder / "output.bin").stat().st_size
                    if label == "M22" and key == "fast_0":
                        output = (folder / "output.bin").read_bytes()
                        assert output[512:] == bytes([0xA5]) * 512
                        result["untouched_suffix_bytes"] = 512
                except TimeoutExpired:
                    result = dict(
                        passed=False, error="timeout after 12 s, no complete output"
                    )
                except RuntimeError as exc:
                    result = dict(passed=False, error=str(exc)[:260])
                assert digest(folder / "input.bin") == suite.inputs[key]
                rows[key] = result
                print(label, key, result, flush=True)
                if label != "M22":
                    assert result["passed"]
        assert len(rows) == 7
    assert results["M22"]["fast_0"]["first_error"]["byte_offset"] == 512
    for key, row in results["M22"].items():
        assert row["passed"] == key.startswith("tiles_7_")
    return results


def snapshots():
    import os
    from unittest.mock import patch
    from core import diagnostics, profiler_service, run_store
    from evaluation.trace_analyzer import audit_loop
    from interfaces.service import invoke

    cases = {}
    profile = {}
    history = {}
    expected = {
        "E28": (1, None),
        "E30": (1, None),
        "M5": (14, "0x80030044"),
        "M7": (2, "0x8003002c"),
    }
    with tempfile.TemporaryDirectory() as tmp:
        for prefix, task in (("E", "glm54-v2-expand"), ("M", "glm54-v2-mat")):
            root = ROOT / "runs" / task
            rows = list(
                map(json.loads, (root / "trajectory.jsonl").read_text().splitlines())
            )
            summary = audit_loop(rows, root, [])
            history[task] = {
                k: summary[k]
                for k in (
                    "effective_eval_count",
                    "ame_register_transfer_count",
                    "syntax_retry_count",
                )
            }
            assert summary["ame_register_transfer_count"] == 2
            for event in rows:
                if event["tool"] != "eval_kernel":
                    continue
                label = prefix + str(event["step"])
                original = event["summary"]
                folder = root / original["run_id"]
                workload = original["workload_id"]
                path = (
                    folder
                    / "source"
                    / ("matmul.mlir" if prefix == "M" else "expand_to_fused.mlir")
                )
                result = cases[label] = dict(
                    run_id=folder.name, source_sha256=digest(path)
                )
                if label in ("E20", "E26"):
                    with patch.dict(os.environ, AKO_RUNS=str(ROOT / "runs")):
                        response = profiler_service.query(
                            task, dict(action="diff_runs", run_id=folder.name)
                        )
                    profile[label] = {
                        key: response.get(key)
                        for key in (
                            "vs_direct_parent",
                            "vs_initial_baseline",
                            "causal_counters",
                            "diagnostic",
                            "path_note",
                            "traffic_delta",
                        )
                    }
                    assert response["vs_direct_parent"]["cycles_delta"] == (
                        3792 if label == "E20" else -12975
                    )
                with patch.dict(
                    os.environ,
                    AKO_RUNS=tmp,
                    AKO_EVIDENCE_DIR=tmp + "/state",
                    AKO_PARENT_RUN="",
                    AKO_CLIENT="offline-replay",
                ):
                    args = dict(
                        task_id=task, workload_id=workload, source_path=str(path)
                    )
                    check = invoke(
                        "precheck_kernel",
                        dict(**args, parent_run_id=original.get("parent_run_id")),
                    )
                    assert check.get("status") in ("ok", "failed"), check
                    result["gate"] = check.get("codegen_probe", {}).get(
                        "status", check["stage"]
                    )
                    if label != "E24":
                        probe = run_store.read(Path(tmp) / task / "last_probe.json")
                        result["probe_ms"] = probe["elapsed_ms"]
                        if label in ("M5", "E28"):
                            assert not probe["cache_hit"]
                            warm = invoke(
                                "precheck_kernel",
                                dict(
                                    **args, parent_run_id=original.get("parent_run_id")
                                ),
                            )
                            probe = run_store.read(Path(tmp) / task / "last_probe.json")
                            result["warm_ms"] = probe["elapsed_ms"]
                            assert probe["cache_hit"] and warm["pass"]
                    if label in expected:
                        warning = check["diagnostic"]
                        assert (
                            warning["kind"] == "ame_register_transfer" and check["pass"]
                        )
                        assert warning["consecutive_hits"] == (
                            2 if label in ("M7", "E30") else 1
                        ), warning
                        result["warning_hits"] = warning["consecutive_hits"]
                    elif label == "E24":
                        assert (
                            not check["pass"]
                            and "llvm.inttoptr" in check["reason"]
                            and "llvm.getelementptr" in check["reason"]
                        )
                    else:
                        assert result["gate"] == "no_match", check
                    if original["status"] == "failed":
                        actual = invoke(
                            "eval_kernel",
                            dict(
                                **args,
                                hypothesis="[roi_cycles] replay rejected v2 snapshot",
                            ),
                        )
                        assert actual.get("failed_stage") == original["failed_stage"], (
                            actual
                        )
                        assert actual["budget_status"]["effective_evals_used"] == 0
                        d = actual["diagnostic"]
                        result["attempt_kind"] = actual["attempt_kind"]
                        result["failed_stage"] = actual["failed_stage"]
                        if label in expected:
                            old = diagnostics.archived_transfer(folder, original)
                            assert old["parent_run_id"] == original["parent_run_id"]
                            assert d["asm_evidence"] == old["asm_evidence"]
                            evidence = d["asm_evidence"]
                            assert (
                                evidence["store_load_pairs"],
                                evidence["pc"],
                            ) == expected[label]
                            assert (
                                d["kind"]
                                == actual["attempt_kind"]
                                == "ame_register_transfer"
                            )
                            assert d["consecutive_hits"] == result["warning_hits"]
                            # Isolated re-builds have no eligible parent. Preserve the
                            # original PC, reason and parent in the replayed diagnostic.
                            result["confirmed_by_rebuild"] = True
                            d.update(
                                parent_run_id=old["parent_run_id"],
                                raw_error=old["raw_error"],
                            )
                        result["diagnostic"] = d
                        if label != "E24":
                            cache = run_store.read(
                                Path(tmp)
                                / task
                                / actual["run_id"]
                                / "codegen_cache.json"
                            )
                            assert path.name in cache["asm_reused"]
                            result["formal_reuse"] = cache["asm_reused"]
                print(label, result["gate"], result.get("attempt_kind", ""), flush=True)
    assert len(cases) == 16
    return dict(history=history, snapshots=cases, profile=profile)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["snapshots", "boundaries"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = snapshots() if args.phase == "snapshots" else boundaries()
    args.output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
