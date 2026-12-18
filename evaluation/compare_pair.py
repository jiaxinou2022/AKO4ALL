"""Publish a matched desktop experiment with reproducible proposals and measured results."""

import argparse
import json
from pathlib import Path

from core.auditor import digest
from core.run_store import read, save, task_dir
from evaluation.trace_analyzer import analyze, markdown, validate
from evaluation.benchmark.gate import status


def arm(task, group, accept):
    root = task_dir(task)
    rows = [json.loads(x) for x in (root / "trajectory.jsonl").read_text().splitlines()]
    trials = [r for r in rows if r["tool"] == "eval_kernel" and "summary" in r]
    if not trials or trials[0]["status"] != "ok":
        raise ValueError("missing successful baseline")
    baseline = root / trials[0]["run_id"]
    identity = dict(
        workload=read(baseline / "workload_spec.json"),
        target=read(baseline / "target.json"),
        sources={p.name: digest(p) for p in (baseline / "source").iterdir()},
        input_sha256=digest(baseline / "functional/input.bin"),
        output_sha256=digest(baseline / "perf/output.bin"),
        cycles=trials[0]["summary"]["performance"]["roi_cycles"],
        client=trials[0]["client"],
        model=trials[0]["model"],
        rounds=len(trials) - 1,
    )
    entries = []
    for number, trial in enumerate(trials):
        if (
            trial.get("group") != group
            or trial.get("round") != str(number)
            or trial["model"] != identity["model"]
            or trial["client"] != identity["client"]
            or trial["summary"]["backend"] != ("legacy" if group == "A" else "gem5")
        ):
            raise ValueError("inconsistent experiment arm")
        proposal = read(root / "turns" / str(number) / "proposal.json")
        summary = trial["summary"]
        if trial["hypothesis"] != proposal["hypothesis"]:
            raise ValueError("hypothesis mismatch")
        p = summary["performance"] or {}
        if summary["status"] == "ok":
            run = root / trial["run_id"]
            if (
                digest(run / "functional/input.bin") != identity["input_sha256"]
                or digest(run / "perf/output.bin") != identity["output_sha256"]
            ):
                raise ValueError(
                    "candidate used different input or produced different output"
                )
        entries.append(
            dict(
                round=number,
                run_id=trial["run_id"],
                proposal=proposal,
                status=summary["status"],
                failed_stage=summary.get("failed_stage"),
                cycles=p.get("roi_cycles"),
                instructions=p.get("instructions"),
                eval_seconds=trial["elapsed_s"],
            )
        )
    candidates = [r for r in trials[1:] if r["status"] == "ok"]
    if accept and candidates:
        candidate = min(
            candidates, key=lambda r: r["summary"]["performance"]["roi_cycles"]
        )
        if candidate["summary"]["performance"]["roi_cycles"] >= identity["cycles"]:
            validate(root / candidate["run_id"], candidate["summary"])
    report = analyze(root, accept)
    for entry, trial in zip(entries, trials, strict=True):
        result = status(root / entry["run_id"], trial["summary"])[1]
        entry["held_out"] = {"passed": True, "failed": False, "unverified": None}[
            result
        ]
    if report["validation"] != "passed":
        raise ValueError("formal export requires full acceptance")
    return identity, report, entries


def compare(a, b, out, accept=False):
    ia, ra, ea = arm(a, "A", accept)
    ib, rb, eb = arm(b, "B", accept)
    if ia != ib:
        raise ValueError(
            "arms have different inputs, baseline, target, client, model or budgets"
        )
    out.mkdir(parents=True, exist_ok=True)
    for group, task, report in (("A", a, ra), ("B", b, rb)):
        trace = []
        for line in (task_dir(task) / "trajectory.jsonl").read_text().splitlines():
            row = json.loads(line)
            if row["tool"] == "query_profile":
                trace.append(
                    {k: row.get(k) for k in ("step", "origin", "arguments", "response")}
                )
        report["profile_trace"] = trace
        save(out / f"{group}.json", report)
        (out / f"{group}.md").write_text(markdown(report))
    comparison = dict(
        workload=ia["workload"]["workload_id"],
        model=ia["model"],
        client=ia["client"],
        rounds=ia["rounds"],
        baseline=ia["cycles"],
        source_sha256=ia["sources"],
        input_sha256=ia["input_sha256"],
        output_sha256=ia["output_sha256"],
        A=ea,
        B=eb,
        best_A=ra["best"],
        best_B=rb["best"],
        speedup_B_over_A=ra["best"] / rb["best"],
    )
    save(out / "pair.json", comparison)
    lines = [
        f"# {ia['model']} · {comparison['workload']}",
        "",
        f"两组均从 {ia['cycles']:,} 周期开始，各提交 {ia['rounds']} 个候选。"
        f"计入基线，A 组最佳 {ra['best']:,} 周期，B 组最佳 {rb['best']:,} 周期。"
        f"B 相对 A 的加速比为 {comparison['speedup_B_over_A']:.4f}×。",
        "",
        "| 轮次 | A 周期 | A 指令 | B 周期 | B 指令 |",
        "|---|---:|---:|---:|---:|",
    ]
    for left, right in zip(ea, eb):
        cells = [str(left["round"])]
        for item in (left, right):
            cells.extend(
                [
                    str(item["cycles"] or item["failed_stage"] + " failed"),
                    str(item["instructions"] or "—"),
                ]
            )
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "## 候选验收", ""])
    for group, entries, report in (("A", ea, ra), ("B", eb, rb)):
        accepted = sum(item["held_out"] is True for item in entries[1:])
        eligible = [
            item["cycles"]
            for item in entries[1:]
            if item["status"] == "ok" and item["held_out"] is True
        ]
        best = f"{min(eligible):,}" if eligible else "无"
        checks = report["acceptance_checks"]
        checked_passes = sum(item["held_out"] is True for item in entries)
        lines.append(
            f"- [{group} 组]({group}.md) 有 {accepted}/{ia['rounds']} 个候选通过全部评测。"
            f"排除基线后最佳候选周期为 {best}。留出验收通过 {checked_passes}/{checks}。"
        )
    lines.extend(
        [
            "",
            "## 统计口径",
            "",
            "两组使用同一模型生成的提案，编译与仿真由本地评测器执行。"
            if ia["client"] != "offline-replay"
            else "本次离线复测使用存档提案，未请求模型。",
            "",
            "A 组只接收旧版周期、指令数及校验结果。B 组另有利用率和按需 Profile。"
            "两组使用相同的静态审计及功能快筛。编译失败计入预算，不参与周期排名。"
            "单个小样本不足以推断跨算子的性能差异。",
            "",
            "[模型提案与逐轮数据](pair.json)",
        ]
    )
    (out / "pair.md").write_text("\n".join(lines) + "\n")
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--accept-best", action="store_true")
    args = parser.parse_args()
    compare(args.a, args.b, args.out, args.accept_best)
