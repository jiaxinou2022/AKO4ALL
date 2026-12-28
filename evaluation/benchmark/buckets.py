"""Primary timing plus optional CModel guard timings. All limits live in the suite."""

from math import isfinite

from core.run_store import read
from core.target_loader import identifier


def config(suite, backend):
    cfg = suite.plan.get("shape_buckets") if backend == "cmodel" else None
    if cfg is None:
        return None
    rows = cfg["buckets"]
    axis = suite.plan["suites"]["boundary"]["axis"]
    widths = suite.plan["suites"]["boundary"]["values"]
    if (
        cfg["run_policy"] not in ("always", "on_primary_competitive")
        or len(rows) < 2
        or rows[0]["role"] != "primary"
        or rows[0]["row_bytes"] != suite.plan["base"][axis]
        or len({identifier(b["id"]) for b in rows}) != len(rows)
        or len({b["row_bytes"] for b in rows}) != len(rows)
        or any(b["role"] != "guard" or b["row_bytes"] not in widths for b in rows[1:])
    ):
        raise ValueError("invalid shape bucket plan or missing boundary")
    for row in rows:
        for key in (
            "min_abs_delta_steps",
            "max_regression_vs_parent_pct",
            "max_regression_vs_baseline_pct",
        ):
            value = row.get(key, cfg["default_" + key])
            if type(value) not in (int, float) or not isfinite(value) or value < 0:
                raise ValueError(f"invalid bucket threshold {key}")
    return cfg


def counters(stats):
    result = dict(
        steps=stats["model_steps"],
        guest_retired=stats["guest_retired"],
        rvv_reqs=sum(h["rvv"] for h in stats["harts"]) if "harts" in stats else None,
        spm_reqs=stats.get("spm_transport", {}).get("requests"),
    )
    if result["steps"] <= 0:
        raise ValueError("invalid guard timing")
    return result


def compare(cfg, bucket, current, parent, baseline, best):
    name = bucket["id"]
    steps = current["steps"]
    row = dict(
        bucket=name, role=bucket["role"], row_bytes=bucket["row_bytes"], **current
    )
    floor = bucket.get("min_abs_delta_steps", cfg["default_min_abs_delta_steps"])
    violations = []
    for label, ref in (("parent", parent), ("baseline", baseline), ("best", best)):
        old = ref["shape_buckets"][name]["steps"] if ref else steps
        delta = steps - old
        pct = 100 * delta / old
        row[label + "_steps"] = old
        row["vs_" + label + "_steps"] = delta
        row["vs_" + label + "_pct"] = round(pct, 3)
        if label == "best":
            continue
        key = "max_regression_vs_" + label + "_pct"
        limit = bucket.get(key, cfg["default_" + key])
        if delta >= floor and pct > limit:
            violations.append(dict(reference=label, threshold_pct=limit))
    row["violations"] = violations
    row["status"] = (
        "regressed"
        if violations
        else "improved"
        if row["vs_parent_steps"] < 0
        else "ok"
    )
    return row


def assess(cfg, sample, parent=None, baseline=None, best=None):
    """Read buckets lazily. Only an uncompetitive primary may skip guard runs."""
    if cfg is None:
        return {}
    primary, *guards = cfg["buckets"]

    def measure(b):
        return compare(cfg, b, sample(b), parent, baseline, best)

    first = measure(primary)
    rows = {first["bucket"]: first}
    out = dict(
        shape_buckets=rows,
        gate_status="passed",
        promoted_to_best=not best or first["vs_best_steps"] < 0,
    )
    if (
        cfg["run_policy"] == "on_primary_competitive"
        and parent
        and first["vs_best_steps"] > 0
        and first["vs_baseline_steps"] > 0
        and any(v["reference"] == "parent" for v in first["violations"])
    ):
        out.update(
            gate_status="rejected_by_primary",
            promoted_to_best=False,
            skipped_buckets=[b["id"] for b in guards],
        )
        return out
    failed = []
    for b in guards:
        row = rows[b["id"]] = measure(b)
        if row["violations"]:
            failed.append(
                dict(row, threshold_pct=row["violations"][0]["threshold_pct"])
            )
    if failed:
        reasons = []
        for row in failed:
            violation = row["violations"][0]
            ref = violation["reference"]
            reasons.append(
                f"{row['bucket']} ({row['row_bytes']} B) 相对{'父版' if ref == 'parent' else '基线'} "
                f"+{row['vs_' + ref + '_pct']:.2f}% 超过 {violation['threshold_pct']}%"
            )
        action = (
            "，".join(reasons)
            + "，未晋升。"
            + cfg.get("repair_hint", "保留主路径，按长度分派后复测。")
        )
        diagnostic = dict(
            kind="shape_bucket_regression",
            failed_stage="guard_bucket_gate",
            promoted_to_best=False,
            primary_summary=first,
            regressed_buckets=failed,
            next_action=action,
            injected_cards=cfg.get("diagnostic_cards", []),
        )
        out.update(
            gate_status="rejected_by_guard_bucket",
            promoted_to_best=False,
            diagnostic=diagnostic,
            decision_hint="repair_guard_bucket",
            suggestion=action,
        )
    return out


def evaluate(cfg, sim, elf, suite, parent, prior):
    best = min(prior, key=lambda r: r["performance"]["roi_cycles"], default=None)
    baseline = prior[0] if prior else None

    def sample(b):
        root = elf.parent.parent
        folder = root / "perf"
        if b["role"] == "guard":
            folder = root / "buckets" / b["id"]
            shape = list(suite.spec["shapes"])
            shape[cfg.get("axis_index", -1)] = b["row_bytes"]
            spec = dict(suite.spec, shapes=shape)
            if not sim._simulate(
                elf, spec, folder, 120, seed=suite.plan["suites"]["perf"][0]["seed"]
            ).passed:
                raise ValueError("guard output mismatch: " + b["id"])
        return counters(read(folder / "model.json"))

    return assess(cfg, sample, parent, baseline, best)
