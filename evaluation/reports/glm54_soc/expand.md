# AKO-Sim · expand_tail · accepted_best

**2,942 → 1,250 model steps (boot to idle)** · 2.3536×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | model steps (boot to idle) | Target fell |
|---|---|---:|---|
| 20261228T061608432884-7c46a852 | baseline | 2942 | — |
| 20261228T061721438916-c045830f | [guest_retired] Replace scalar byte tail with one overlapping 16-byte vector copy/zero at offset width-16 when width>=16 (fallback scalar loop for width<16); replace per-row divui with nested token/k loops. For width=63 each row goes 3 vec + 15 scalar bytes -> 4 vec; expect retired 1181->~500 and model_steps 2942->~1400. | 1997 | yes |
| 20261228T061855430157-5246209b | [committed_insts] Add a vector<32xi8> fast path for width>=32 (bulk loop + overlapping 32B tail vector); width=63 rows go from 4x16B RVV ops to 2x32B RVV ops per load/store. If the model counts per instruction, rvv 62->~34 and model_steps 1997->~1350; if lowered to two 16B ops each, no change and I restore. | 1250 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261228T061855430157-5246209b |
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
| precheck_calls | 7 |
| precheck_caught_errors | 4 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 0 |
| syntax_retry_count | 4 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 0 |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 21 |
| logged_calls | 21 |
| agent_prechecks | 7 |
| agent_profiles | 6 |
| agent_restores | 3 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 1.0 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 0.952 |
| evaluation_s | 2.391 |

## Profile calls

- get_hart_counters × 1 (model requests 1)
- get_hotspot_pcs × 3 (model requests 3)
- diff_runs × 2 (model requests 2)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
