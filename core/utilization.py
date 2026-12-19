def utilization(metrics, hardware, workload):
    cycles = metrics.roi_cycles
    if cycles <= 0:
        raise ValueError("non-positive cycles")
    units = hardware["compute_units"]
    primary = workload["primary_unit"]
    peak = units[primary]["peak_ops_per_cycle"]
    bw = hardware["memory_hierarchy"][hardware["bandwidth_level"]][
        "peak_bytes_per_cycle"
    ]
    compute = workload["effective_ops"] / peak if peak else None
    memory = workload["min_memory_bytes"] / bw if bw else None
    util = compute / cycles if compute is not None else None
    active = {
        k: metrics.active_cycles[k] / cycles
        if metrics.active_cycles.get(k) is not None
        else None
        for k in units
    }
    # A transfer workload uses output bytes as work. Matrix busy cycles
    # cannot serve as the denominator for a transfer-bandwidth estimate.
    tile_unit = active.get(primary)
    efficiency = bound = None
    if compute is not None and memory is not None:
        efficiency = max(compute, memory) / cycles
        bound = "compute_bound" if compute >= memory else "memory_bound"
        if (
            metrics.stalls
            and sum(v for k, v in metrics.stalls.items() if k in ("sync", "latency"))
            > cycles / 2
        ):
            bound = "sync_or_latency_bound"
    result = {
        "effective_compute_util": util,
        "mem_bw_util": metrics.memory_bytes / cycles / bw
        if metrics.memory_bytes is not None and bw
        else None,
        "roofline_efficiency": efficiency,
        "bound_type": bound,
        "unit_active_ratio": active,
        "tile_efficiency": util / tile_unit if tile_unit and util is not None else None,
        "hybrid_overlap_ratio": metrics.overlap_cycles / cycles
        if metrics.overlap_cycles is not None
        else None,
    }
    result["missing_metrics"] = [k for k, v in result.items() if v is None] + [
        "unit_active_ratio." + k for k, v in active.items() if v is None
    ]
    result["roofline_basis"] = "theoretical_data_only"
    constraints = hardware.get("microarch_constraints", {})
    knobs = constraints.get("assumed", {})
    no_cache = constraints.get("verified_from_config", {}).get("has_l1_cache") is False
    share = metrics.ifetch_share
    used = result["mem_bw_util"]
    if (
        (
            no_cache
            or (share is not None and share >= knobs.get("ifetch_share_threshold", 0.5))
        )
        and used is not None
        and used < knobs.get("bandwidth_util_threshold", 0.30)
    ):
        result["bound_type"] = "ifetch_and_latency_bound"
        label = f"{share:.1%}" if share is not None else "unknown"
        result["bottleneck_hint"] = (
            f"IFetch {label} of DRAM, BW {used:.1%}. Check dynamic instructions, code size and stack reloads."
        )
    return result
