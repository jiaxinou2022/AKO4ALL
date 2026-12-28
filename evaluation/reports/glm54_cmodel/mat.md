# AKO-Sim · ame_matmul · accepted_best

**14,263 → 2,700 model steps (boot to idle)** · 5.2826×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | model steps (boot to idle) | Target fell |
|---|---|---:|---|
| 20261228T045407195065-7619ce07 | baseline | 14263 | — |
| 20261228T045454479104-dc1466ac | [model_steps] tiles=16: hoist 16 shared-B loads out of tile loop, per row load 4 a once and unroll 4 accumulators; expected retired 12057 -> ~3000 and model_steps 14263 -> ~5000, risk of register spills | 2973 | yes |
| 20261228T045806439008-164eef0c | [model_steps] tiles=16: fully unroll the 4-row loop so a/out addresses fold into lw/sw immediates and per-row i*4 + 3 addi + loop overhead (~7 inst/row) disappear; expected retired 3455 -> ~2800 and model_steps 2973 -> ~2500 | 2700 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261228T045806439008-164eef0c |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 3 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 66.67% |
| model_profile_rate | 33.33% |
| model_rounds | 3 |
| backend | cmodel |
| timing_unit | model_steps |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 100.00% |
| tagged_trials | 2 |
| delta_effective_compute_util | unavailable |
| delta_roofline_efficiency | unavailable |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 0 |
| regression_responses | 0 |
| regression_response_rate | unavailable |
| effective_eval_count | 3 |
| precheck_calls | 6 |
| precheck_caught_errors | 3 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 0 |
| syntax_retry_count | 3 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 0 |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 15 |
| logged_calls | 15 |
| agent_prechecks | 6 |
| agent_profiles | 3 |
| agent_restores | 2 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 1.0 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 1.309 |
| evaluation_s | 2.484 |

## Profile calls

- diff_runs × 2 (model requests 2)
- get_hotspot_pcs × 1 (model requests 1)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
