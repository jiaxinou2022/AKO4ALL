---
name: ako-sim-opt
description: Optimize AME MLIR kernels autonomously with AKO-Sim, gem5 and audited ROI feedback.
---

# Autonomous AKO loop

Use the six AKO MCP tools yourself. If unavailable and shell execution is permitted use python3 -m interfaces.cli in the repository root with the corresponding arguments shown below. No manual patch exchange, external harness or evaluation scripts. Read HINTS.md. Use one unique task T per workload W. Work directly on the repo-relative candidate file F under candidates/ or runs/T/work/. Preserve all inputs, driver, ROI and output semantics, including tails, invalid routes and padding. Never specialize for test data.

1. Call get_target_info(task_id=T) first (target-info --task T). Read microarch_constraints and top_pitfalls. Request doc_topic hardware_constraints if needed. Unavailable counters stay unknown.
2. Call precheck_kernel(task_id=T,source_path=F) (precheck --task T --src F), then eval_kernel(task_id=T,source_path=F,workload_id=W,hypothesis="baseline") (eval --task T --src F --workload W --hypothesis baseline). Save baseline and best ID. The default budget includes this evaluation.
3. Before editing, state a quantified hypothesis beginning with [committed_insts], [ifetch_bytes], [MemRead], [IntDiv] or [roi_cycles]. Estimate the change in operations, issue or latency cost, fetch traffic and risk of extra reloads. Use the measured 9-cycle divisor cost. Make one focused file edit. Precheck the exact file again, repair errors and repeat until pass. Syntax retries do not consume effective evaluations. After five consecutive failures restore a verified version.
4. Evaluate the checked file with the hypothesis and parent_run_id (CLI --parent ID). Only audited, correct runs with ROI cycles can compete. After every successful change call query_profile with task_id T and request_json object {"action":"diff_runs","run_id":"NEW","base_run_id":"PARENT"} (profile --task T --json JSON). Compare best if different. Check inst_counts_delta, traffic_delta and asm_diff, then explain which prediction held. For hotspots use {"action":"get_hotspot_pcs","run_id":"ID","cycles":4096,"auto_reprofile_if_missing":true}. Only the sampled window is counted. Never equate event gaps with measured stall causes.
5. After two measured attempts without progress in one direction use restore_run(task_id=T,run_id="best",dest_path=F) (restore --task T --run best --dest F), then switch approaches. The alias baseline is also valid. Use list_runs(task_id=T) (runs --task T) for history.
6. Continue until effective_evals_used reaches effective_evals_limit or measured convergence. Restore best to F, report IDs, speedup, failed attempts, evidence and limits. Record decisions in ITERATIONS.md or the designated experiment log. Independent held-out acceptance is required before adoption.
