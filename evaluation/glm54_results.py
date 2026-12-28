"""Verify named runs, export public results and compare precheck streams at equal budgets."""

import argparse
import json
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.registry import get_backend
from core.auditor import digest
from core.knowledge.index_store import search_knowledge
from core.run_store import read, save, task_dir
from core.target_loader import ROOT
from core.target_guidance import syntax_issue
from evaluation.benchmark.gate import status
from evaluation.benchmark.publish import measure
from evaluation.benchmark.suite import Suite
from evaluation.glm54_study import ARMS
from evaluation.soc_history import issue
from evaluation.trace_analyzer import analyze, public_trace

OUT = ROOT / "evaluation/reports/glm54_rag"
HISTORY = ["glm54-soc-ztt-c", "glm54-soc-ztt-d", "glm54-soc-expand"]


def syntax(event):
    err = event["response"]["errors"][0]
    if "raw" in err:
        first, *lines = err["raw"].splitlines()
        return (
            syntax_issue(" ".join(lines), first)
            or first.split("error:")[-1].strip()[:70]
        )
    return err.get("syntax_issue") or issue(event)


def counts(rows):
    pre = [x for x in rows if x["tool"] == "precheck_kernel"]
    failures = []
    seen = set()
    for i, row in enumerate(pre):
        if row.get("attempt_kind") != "syntax_retry":
            continue
        family = syntax(row)
        next_check = pre[i + 1] if i + 1 < len(pre) else None
        failures.append(
            dict(
                step=row["step"],
                family=family,
                repeat=family in seen,
                next_precheck_ok=next_check["status"] == "ok" if next_check else None,
                intervening_restore=any(
                    x["tool"] == "restore_run"
                    for x in rows
                    if row["step"]
                    < x["step"]
                    < (next_check["step"] if next_check else len(rows) + 1)
                ),
            )
        )
        seen.add(family)
    return dict(
        prechecks=len(pre),
        syntax=len(failures),
        repeated=sum(x["repeat"] for x in failures),
        non_parser_failures=[
            x["step"]
            for x in pre
            if x["status"] != "ok" and x["attempt_kind"] != "syntax_retry"
        ],
        errors=failures,
    )


@cache
def extra_widths(folder):
    pack = read(folder / "target.json")
    sim = get_backend("cmodel", pack)
    elf = folder / "build" / pack["toolchain"]["elf"]
    result = {}
    prev = read(OUT.parent / "glm54_soc/extra_widths.json")
    known = {case["shapes"][-1]: case for case in prev}
    with TemporaryDirectory() as tmp:
        for width in sorted(set(range(1, 68)) | set(known)):
            case = known.get(
                width, dict(shapes=[2, 3, width], distribution="shuffled", seed=97)
            )
            dst = Path(tmp) / str(width)
            spec = dict(
                Suite("expand_tail").spec,
                shapes=case["shapes"],
                distribution=case["distribution"],
            )
            check = sim._simulate(elf, spec, dst, 60, seed=case["seed"])
            if width in known and digest(dst / "input.bin") != case["input_sha256"]:
                raise ValueError("width input not identical")
            ok = check.passed and (
                width not in known
                or digest(dst / "output.bin") == case["output_sha256"]
            )
            result[width] = read(dst / "model.json")["model_steps"] if ok else None
    return result


def verify(task):
    root = task_dir(task)
    rows = list(map(json.loads, (root / "trajectory.jsonl").read_text().splitlines()))
    if not all(
        x["mcp_peer"] == "qoder-desktop-mcp-host"
        and x["client"] == "qoder"
        and x["model"] == "glm-5.4"
        and x["invocation_source"] == "agent_autonomous"
        for x in rows
    ):
        raise ValueError("mixed trace")
    trials = [x for x in rows if x["tool"] == "eval_kernel" and x.get("summary")]
    good = [x for x in trials if x["status"] == "ok"]
    if not good:
        raise ValueError("no timed run")
    base = good[0]
    before_third = rows[: good[2]["step"]] if len(good) >= 3 else rows
    report = analyze(root, accept=True)
    result = measure(task, report["best_run"])
    folder = root / result["run"]
    initial = root / base["run_id"]
    art = read(initial / "artifacts.json")
    hashes = {k: v for k, v in art.items() if k.startswith("source/")}
    workload = result["workload"]
    old = read(OUT.parent / "glm54_soc/joint.json")["synthetic"]["items"]
    prior = next(o for o in old if o["workload"] == workload)
    historic = task_dir(prior["task"]) / prior["baseline_run"]
    if not (
        result["input_sha256"] == prior["input_sha256"]
        and result["baseline"] == prior["baseline"]
        and digest(initial / "build/kernel.elf")
        == digest(historic / "build/kernel.elf")
        and base["summary"]["config_sha256"]
        == read(historic / "summary.json")["config_sha256"]
        and all(read(historic / "artifacts.json")[k] == v for k, v in hashes.items())
    ):
        raise ValueError("different baseline")
    checks = {}
    for key in Suite(workload).ids("boundary"):
        pair = [r / "checks" / key for r in (initial, folder)]
        for file in ("input.bin", "output.bin"):
            if digest(pair[0] / file) != digest(pair[1] / file):
                raise ValueError("boundary mismatch")
        checks[key] = [read(p / "model.json")["model_steps"] for p in pair]
    data = dict(
        task=task,
        workload=workload,
        arm=ARMS.get(task),
        calls=len(rows),
        baseline_source=hashes,
        baseline_elf=digest(initial / "build/kernel.elf"),
        config=base["summary"]["config_sha256"],
        first_three=counts(before_third),
        full=counts(rows),
        elapsed_s=round(sum(x["elapsed_s"] for x in rows), 3),
        attempts=[],
        search=[],
        auto=[
            card
            for x in rows
            if x["tool"] == "get_target_info" and x["step"] < base["step"]
            for card in x.get("retrieved_card_ids", [])
        ],
        target_info=[
            dict(
                step=x["step"],
                arguments=x["arguments"],
                cards=x.get("retrieved_card_ids", []),
                matches=x.get("knowledge_ids", []),
            )
            for x in rows
            if x["tool"] == "get_target_info"
        ],
        diff_runs=sum(
            x["tool"] == "query_profile"
            and x["arguments"]["request_json"].get("action") == "diff_runs"
            and x["status"] == "ok"
            for x in rows
        ),
        failed_calls=[
            [x["step"], x["tool"], x.get("attempt_kind")]
            for x in rows
            if x["status"] != "ok"
        ],
        selected=report["best_run"],
        speedup=report["speedup"],
        release=result,
        boundaries=checks,
        checks={
            stage: len(read(folder / (stage + ".json"))["checks"])
            for stage in ("acceptance", "release")
        },
    )
    if task in ARMS:
        if any(
            x["tool"] == "search_knowledge" and x["status"] == "ok" for x in rows
        ) != ARMS[task][0] or (data["auto"] and not ARMS[task][0]):
            raise ValueError("wrong study arm")
        public_trace(root, OUT / (task + ".jsonl"))
        for name in hashes:
            filename = Path(name).name
            src = folder / name
            dest = OUT / "sources" / task / filename
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(src.read_bytes())
            data["restored_selected"] = digest(
                ROOT / "candidates" / task / filename
            ) == digest(src)
    if workload == "expand_tail":
        reference = task_dir(prior["task"]) / prior["baseline_run"]
        data["width_baseline"] = extra_widths(reference)
        if None in data["width_baseline"].values():
            raise ValueError("baseline fails scan")
        for candidate in sorted(
            good, key=lambda row: row["summary"]["performance"]["model_steps"]
        ):
            path = root / candidate["run_id"]
            if (
                path != folder
                and path != initial
                and not status(path, candidate["summary"])[0]
            ):
                continue
            scan = extra_widths(reference if path == initial else path)
            data.setdefault("width_scans", {})[path.name] = scan
            if None in scan.values():
                continue
            data["after_scan"] = result if path == folder else measure(task, path.name)
            if path != folder:
                for name in hashes:
                    dest = OUT / "sources" / task / "fallback" / Path(name).name
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    dest.write_bytes((path / name).read_bytes())
            break
        if "after_scan" not in data:
            raise ValueError("no passing candidate")
    for x in rows:
        args = x["arguments"]
        if x["tool"] == "search_knowledge" and x["status"] == "ok":
            ans = search_knowledge(
                **{k: v for k, v in args.items() if k not in ("target_id", "task_id")},
                target=args["target_id"],
            )
            assert [c["id"] for c in ans["matches"]] == x["knowledge_ids"]
            data["search"].append(
                dict(
                    step=x["step"],
                    kind=args.get("kind", "all"),
                    query=args["query"],
                    ids=x["knowledge_ids"],
                    mode_replayed=ans["mode"],
                )
            )
    for x in trials:
        s = x["summary"]
        perf = s.get("performance") or {}
        folder = root / x["run_id"]
        counters = s.get("soc_counters", {}).get("harts", [])
        data["attempts"].append(
            dict(
                step=x["step"],
                run=x["run_id"],
                parent=x.get("parent_run_id"),
                model_steps=perf.get("model_steps"),
                retired=perf.get("instructions"),
                mma=sum(h["ztt_mma"] for h in counters),
                rvv=sum(h["rvv"] for h in counters),
                verdict=status(folder, s)[1:],
                stage=s.get("failed_stage"),
            )
        )
    enrich(data, report)
    save(OUT / (task + ".json"), data)
    print(
        task,
        [x["model_steps"] for x in data["attempts"]],
        result["cycles"],
        data["first_three"]["syntax"],
        data.get("restored_selected"),
        flush=True,
    )


def enrich(data, report):
    root = task_dir(data["task"])
    data["audit"] = report["autonomy_check"]
    for run in data["attempts"]:
        folder = root / run["run"]
        run["elf_sha256"] = digest(folder / "build/kernel.elf")
        run["source_sha256"] = {
            key: value
            for key, value in read(folder / "artifacts.json").items()
            if key.startswith("source/")
        }
        run["spm_requests"] = read(folder / "summary.json")["soc_counters"][
            "spm_transport"
        ]["requests"]


def aggregate(tasks, window):
    rows = [read(OUT / (task + ".json")) for task in tasks]
    counts = {
        metric: sum(d[window][metric] for d in rows)
        for metric in ("prechecks", "syntax", "repeated")
    }
    errors = [e for d in rows for e in d[window]["errors"]]
    return dict(
        tasks=tasks,
        **counts,
        error_rate=counts["syntax"] / counts["prechecks"],
        repeat_rate=counts["repeated"] / counts["syntax"] if counts["syntax"] else None,
        next_ok_without_restore=sum(
            bool(e["next_precheck_ok"]) and not e["intervening_restore"] for e in errors
        ),
        next_available_without_restore=sum(
            e["next_precheck_ok"] is not None and not e["intervening_restore"]
            for e in errors
        ),
    )


def summarize():
    groups = dict(
        history_full=aggregate(HISTORY, "full"),
        history_equal=aggregate(HISTORY, "first_three"),
        new=aggregate(list(ARMS), "first_three"),
    )
    for i, key in enumerate(("retrieval", "diagnosis")):
        for value in (True, False):
            group = [task for task, arm in ARMS.items() if arm[i] == value]
            groups[key + ("_on" if value else "_off")] = aggregate(group, "first_three")
    save(OUT / "metrics.json", groups)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tasks", nargs="+", choices=HISTORY + list(ARMS))
    tasks = cli.parse_args().tasks
    for task in tasks:
        verify(task)
    if set(tasks) == set(HISTORY + list(ARMS)):
        summarize()
