# AKO-Sim · expand_tail · accepted_best

**6,109 → 2,935 model steps (boot to idle)** · 2.0814×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | model steps (boot to idle) | Target fell |
|---|---|---:|---|
| 20261228T045128793388-ee39e907 | baseline | 6109 | — |
| 20261228T045309322689-44e8e880 | [model_steps] width=63: copy loop 378 byte-iters -> 18 vector iters + 90 tail byte-iters, expected retired ~3578 -> ~1900 and model_steps 6109 -> ~4500 if vector load/store cost like scalar ops | 3670 | yes |
| 20261228T045351939339-4b13726a | [model_steps] width=63: pad loop 189 byte stores -> 9 vector stores + 45 tail byte stores, expected retired 1726 -> ~1060 and model_steps 3670 -> ~2900 | 2935 | yes |
| 20261228T045904252745-a603f27d | [model_steps] add <alignment = 1> to the 3 vector load/store sites on byte rows (no algorithm change); addresses were already byte-aligned so generated RVV code should be identical, expected model_steps 2935 and retired 1176 unchanged | 2935 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261228T045904252745-a603f27d |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 4 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 100.00% |
| model_profile_rate | 75.00% |
| model_rounds | 4 |
| backend | cmodel |
| timing_unit | model_steps |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 66.67% |
| tagged_trials | 3 |
| delta_effective_compute_util | unavailable |
| delta_roofline_efficiency | unavailable |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 0 |
| regression_responses | 0 |
| regression_response_rate | unavailable |
| effective_eval_count | 4 |
| precheck_calls | 7 |
| precheck_caught_errors | 2 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 0 |
| syntax_retry_count | 2 |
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
| agent_profiles | 5 |
| agent_restores | 2 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 0.6666666666666666 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 0.835 |
| evaluation_s | 3.282 |

## Profile calls

- get_hotspot_pcs × 2 (model requests 2)
- diff_runs × 3 (model requests 3)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
