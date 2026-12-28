# AKO-Sim · ame_matmul · accepted_best

**730 → 444 model steps (boot to idle)** · 1.6441×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | model steps (boot to idle) | Target fell |
|---|---|---:|---|
| 20261228T061225433040-fd47558a | baseline | 730 | — |
| 20261228T061444276899-91815ca8 | [model_steps] ako_ztt per-call prologue (sd s3,0x8(sp) ~60 steps, addi sp ~39 steps per call, 16 calls) dominates; batching 4 tiles per hart into one rows=16 call cuts calls 16->4 and removes 12 prologues: model_steps 730-><=540 (-25%), guest_retired 659-><=420, per-hart ztt_load 12-><=6. Risk: rows>4 internal row layout may not match tile-contiguous layout; oracle decides. | 444 | yes |
| 20261228T061522981324-99371647 | [guest_retired] Replace divsi/remsi plus a second tail loop with a single scf.for of constant step 8 using rem=tiles-i and rows=minsi(rem,8)*4. Saves one ~9-cycle division and one loop setup per hart: guest_retired 399-><=365, model_steps 444-><=428 (~-3%). Per-call rows unchanged (16 for 4 local tiles). | 429 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261228T061444276899-91815ca8 |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 3 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 66.67% |
| acceptance_checks | 3 |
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
| agent_profiles | 5 |
| agent_restores | 3 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 1.0 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 0.848 |
| evaluation_s | 1.929 |

## Profile calls

- get_hart_counters × 1 (model requests 1)
- get_hotspot_pcs × 2 (model requests 2)
- diff_runs × 2 (model requests 2)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
