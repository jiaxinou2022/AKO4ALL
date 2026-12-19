# AKO-Sim · expand_tail · accepted_best

**80,632 → 22,804 ROI cycles** · 3.5359×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 1/1

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261219T131447700709-3f8370d3 | baseline | 80632 | — |
| 20261219T131614229037-831d6e22 | [committed_insts] Generic path byte tail (63 B rows, 6 routes, 378 iterations) replaced by unaligned 8 B copies: 7 aligned-prefix iterations + 1 overlapping final block at row_bytes-8, rows < 8 keep byte loop. Expect committed_insts 3345 -> ~700, ifetch_bytes 80576 -> ~17000, roi_cycles 80632 -> ~18000. | 58894 | yes |
| 20261219T132604632337-4ee48c8a | [roi_cycles] Replace byte stores in generic path with destination-aligned wide stores (lead bytes, 8-byte words, overlapping 4/2/1 tail) for both the copy tail and padding zero rows. Stores are DRAM transactions (~100 cycles each): expect dyn_stores ~594 -> ~200, data_write_bytes up, committed_insts 2054 -> ~2300, roi_cycles 58894 -> ~30000. | 45400 | yes |
| 20261219T132744043207-3a0fe4b8 | [MemRead] Replace the 8-lbu word gather with two aligned ld + srl/sll/or funnel (last word keeps byte loads; unaligned-before-row source base falls back). Expect dyn_loads 435 -> ~220, committed_insts 2140 -> ~1750, roi_cycles 45400 -> ~24000. | 34708 | no |
| 20261219T133054446478-4ff4ca39 | [committed_insts] Funnel loop unrolled x2 (step 16 + trailing single word), aligned-source path loops over all words without a separate last-word gather; last word keeps byte gather to stay inside the row. Expect committed_insts 1598 -> ~1470, committed_branches 250 -> ~230, roi_cycles 34708 -> ~31000. | 31337 | yes |
| 20261219T133515180571-300da8a3 | [roi_cycles] Three-pass generic path: copy pass uses one AME 64 B block for rows whose tail >= 56 (overrun <= 8 B into row p+1, requires t+1<n and p+1<m), zero pass moved after copies (AME block when p+1<m), fix-up pass recopies first 64-tail bytes of every valid target. Expect committed_insts 1560 -> ~900, ame_insts 2 -> ~14, dyn_stores 138 -> ~90, roi_cycles 31337 -> ~20000. | 22804 | yes |
| 20261219T133711136117-9a40b970 | [committed_insts] Drop matrix iter_args across token/slot loops; rebuild zero matrix per valid route (msettyp+mzero) as block-loop seed to cut cross-loop register pressure and stack reloads. Expect ame_insts 4 -> ~12 (+~130 busy cycles), dynamic stack reloads ~70 -> ~40, committed_insts 1096 -> ~1000, roi_cycles 22804 -> ~20500. | 26971 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261219T133515180571-300da8a3 |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 7 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 57.14% |
| model_profile_rate | 57.14% |
| model_rounds | 7 |
| backend | gem5 |
| invalid_request_rate | 14.29% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 66.67% |
| tagged_trials | 6 |
| delta_effective_compute_util | +0.02786 pp |
| delta_roofline_efficiency | +0.20049 pp |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 1 |
| regression_responses | 1 |
| regression_response_rate | 100.00% |
| effective_eval_count | 7 |
| precheck_calls | 10 |
| precheck_caught_errors | 1 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 1 |
| syntax_retry_count | 1 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 0 |
| final_matches_accepted | True |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 29 |
| logged_calls | 29 |
| agent_prechecks | 10 |
| agent_profiles | 7 |
| agent_restores | 1 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 0.16666666666666666 |
| hypothesis_profile_hit_rate | 0.16666666666666666 |
| complete_loop | False |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 6.403 |
| evaluation_s | 55.183 |

## Profile calls

- diff_runs × 1 (model requests 1)
- get_hotspot_pcs × 6 (model requests 6)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
