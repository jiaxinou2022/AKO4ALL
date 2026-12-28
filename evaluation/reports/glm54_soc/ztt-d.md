# AKO-Sim · ame_matmul · accepted_best

**730 → 427 model steps (boot to idle)** · 1.7096×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | model steps (boot to idle) | Target fell |
|---|---|---:|---|
| 20261228T061252196191-3458c730 | baseline | 730 | — |
| 20261228T061344920801-6ab0a9c1 | [model_steps] Merge each hart's local tiles into ako_ztt calls of up to 8 tiles (rows=32); for tiles=16 each hart goes from 4 calls (rows=4) to 1 call (rows=16), ztt_load 12->3 per hart, loop overhead removed; expect guest_retired 659->~150 and model_steps 730->~300. | 431 | yes |
| 20261228T061551356288-7949b05e | [guest_retired] Replace div/rem/if structure with scf.for step=8 over tile blocks (rows=min(tiles-t,8)*4); removes 4 muls in loop body and 3 pre-computed values, live-across-loop values 7->5 so fewer callee-saved spills; expect retired 375->~340 and model_steps 431->~415. | 427 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261228T061551356288-7949b05e |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 3 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 100.00% |
| model_profile_rate | 66.67% |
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
| precheck_calls | 4 |
| precheck_caught_errors | 1 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 0 |
| syntax_retry_count | 1 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 0 |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 16 |
| logged_calls | 16 |
| agent_prechecks | 4 |
| agent_profiles | 5 |
| agent_restores | 1 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 1.0 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 1.71 |
| evaluation_s | 1.954 |

## Profile calls

- get_hart_counters × 1 (model requests 1)
- diff_runs × 2 (model requests 2)
- get_hotspot_pcs × 2 (model requests 2)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
