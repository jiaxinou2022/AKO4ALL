"""Diagnostics only. The caller supplies the gate's comparable eligible runs."""


def perf_shape_profile(suite):
    shape = dict(suite.plan["base"])
    axis = suite.plan["suites"]["boundary"]["axis"]
    value = shape[axis]
    if axis == "width":
        shape["row_bytes"] = shape.pop("width")
    lo, hi = suite.plan["rules"]["domain"][axis]
    return dict(
        **shape,
        is_even=value % 2 == 0,
        mod_8=value % 8,
        contract_domain_reminder=f"{axis}={value} for perf only. Keep guards for {lo}..{hi}.",
    )


def feedback(summary, prior, parent, hardware):
    cycles = summary["performance"]["roi_cycles"]
    best = min(prior, key=lambda r: r["performance"]["roi_cycles"])

    def change(row):
        base = row["performance"]["roi_cycles"]
        return dict(
            cycles_delta=cycles - base,
            pct_change=round(100 * (cycles - base) / base, 3),
        )

    def delta(group, key):
        old, new = (r.get(group, {}).get(key) for r in (parent, summary))
        return new - old if None not in (old, new) else None

    changed = None
    if parent.get("normalized_asm_hash") and summary.get("normalized_asm_hash"):
        changed = parent["normalized_asm_hash"] != summary["normalized_asm_hash"]
    vs = dict(
        parent_run_id=parent["run_id"],
        **change(parent),
        ifetch_bytes_delta=delta("traffic_breakdown", "ifetch_bytes"),
        inst_counts_delta={
            k: delta("inst_counts", v)
            for k, v in [
                ("committed", "committed_insts"),
                ("MemRead", "MemRead"),
                ("IntAlu", "IntAlu"),
            ]
        },
        asm_changed=changed,
        code_size_bytes_delta=delta("asm_summary", "code_size_bytes"),
        stack_reload_delta=delta("asm_summary", "reloads"),
    )
    comparison = dict(run_id=best["run_id"], **change(best))
    diff = comparison["cycles_delta"]
    result = dict(vs_parent=vs, vs_best=comparison)
    if changed is False:
        hint, advice = "noop_asm_unchanged", "Same assembly. Change strategy."
    elif diff * 20 > best["performance"]["roi_cycles"]:
        hint, advice = (
            "regressed_consider_restore",
            "Restore trial best and switch strategy.",
        )
        result["restore_target"] = best["run_id"]
    elif abs(diff) <= hardware.get("measurement_noise_floor_cycles", 0):
        hint, advice = "within_noise_floor", "Within layout noise. Check counts."
    elif diff < 0:
        hint, advice = "new_trial_best", "Verify across shapes before adoption."
    else:
        hint, advice = "slower_than_best", "Check fetch and reload costs."
    return dict(**result, decision_hint=hint, suggestion=advice)
