---
name: ako-sim-opt
description: Optimize simulator workloads with audited kernels, measured ROI cycles and on-demand profiling.
---

# Optimization loop

1. Read local hints. Select an immutable workload under evaluation/workloads and a writable candidate outside the harness. Use get_target_info (`target-info --target ID`) for extensions and the documentation index.
2. Establish a baseline via eval_kernel (`eval --task T --src PATH --workload W --hypothesis TEXT`). Keep the run ID. Check compilation, audit and functional results before comparing performance.
3. Read effective compute and bandwidth utilization, Roofline efficiency, bound_type and missing_metrics. A model bound is a hypothesis. Do not infer activity from an absent counter.
4. Request only the profile needed via query_profile (`profile --task T --json JSON`). Start with get_isa_mix, get_stall_breakdown or get_memory_hierarchy. Send an object such as `{"run_id":"ID","action":"get_isa_mix","top_k":5}`. For get_hotspot_pcs or get_pipeline_window, specify start_cycle and cycles within one ROI. Set auto_reprofile_if_missing only when needed. Follow supported_actions on unsupported responses.
5. Fetch a relevant doc_topic with get_target_info (`--topic TOPIC`). State the expected decrease in a measurable counter as `[metric] reason`, then edit one kernel and evaluate with that hypothesis. Correct failures before pursuing speed.
6. Use diff_runs with base_run_id and run_id. Compare against both the previous run and the best verified run. Check regressions on the requested workloads. Use list_runs (`runs --task T`) for history.
7. Record the hypothesis, edits, correctness, cycles, counter changes and next decision in ITERATIONS.md. Stop at budget, retain the best verified source and report unsupported measurements.
