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
        "tile_efficiency": util / active[primary]
        if active[primary] and util is not None
        else None,
        "hybrid_overlap_ratio": metrics.overlap_cycles / cycles
        if metrics.overlap_cycles is not None
        else None,
    }
    result["missing_metrics"] = [k for k, v in result.items() if v is None] + [
        "unit_active_ratio." + k for k, v in active.items() if v is None
    ]
    return result
