# AKO-Sim · expand_tail · accepted_best

**80,632 → 27,276 ROI cycles** · 2.9562×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 1/1

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261218T143828183779-46c4a152 | baseline | 80632 | — |
| 20261218T144057430465-ee931999 | [committed_insts] generic tail copy as 8B/4B/1B chunk loops instead of byte loop: 63 iters -> 7+1+3 per route, expect ~3345 -> ~1900 insts, roi 80632 -> ~45K | 59033 | yes |
| 20261218T144200124247-0163611d | [committed_insts] wide 8B/4B/1B zero fill of padding-row tail instead of byte stores: 63 -> 11 iterations per padding row, 3 rows, expect ~2145 -> ~1600 insts, roi 59033 -> ~45K | 41395 | yes |
| 20261218T144600827230-7aa5f49a | [committed_insts] replace alignment=1 i64 chunk loop (expanded by LLVM into 8 lbu + 7 slli/or + 8 sb) with explicit 8-way byte unrolled loop: ~33 -> ~19 inst per 8B, 7 chunks x 6 routes, expect ~1685 -> ~1100 insts, roi 41395 -> ~28K | 40251 | no |
| 20261218T144904607719-6e9d214c | [MemRead] runtime-aligned zero fill of padding tail: byte stores up to 8B boundary (<=7), then honest alignment=8 sd zero words, then byte remainder; ~63 DRAM accesses -> ~14 per padding row, 3 rows, expect ~150 fewer data accesses (~4.5K cycles), roi 40251 -> ~36K | 44043 | no |
| 20261218T145542812001-18106cc0 | [committed_insts] honest runtime-aligned src loads: byte-copy <=7 lead bytes, then alignment=8 ld per 8B word (address proven aligned) with alignment=1 store (LLVM byte-expands stores, which are cheap), then byte tail. Inst count ~flat (+~25 setup/lead per route), loads 378 -> ~114. If blocking load latency is costly expect ~-5K cycles, else ~+1K; test 40251 -> ~35K | failed | — |
| 20261218T145621618692-4c7c8803 | [committed_insts] honest runtime-aligned src loads via GEP: byte-copy <=7 lead bytes, then alignment=8 ld per 8B word (address proven aligned at runtime) with alignment=1 store (byte-expanded), then byte tail. Inst ~flat, loads 378 -> ~114; if blocking load latency is costly expect ~-5K cycles, else ~+1K; test 40251 -> ~35K | 27276 | no |
| 20261218T145757000851-9d3f1f13 | [committed_insts] drop the dead !bytes matrix-state iter_args from generic token/slot/block loops (tile is stored immediately, chain never used): removes phi copies across hot loops and shortens the matrix live range, expect spills/reloads 34 -> ~24 and inst -60, roi 27276 -> ~25.5K | failed | — |
| 20261218T145823378852-80ce388e | [committed_insts] drop dead !bytes matrix-state iter_args from generic token/slot/block loops and seed each route with a locally built zero matrix (msettyp+mzero per valid route, 2 AME ops ~32 issue cycles) to shorten the matrix live range across hot loops: expect spills/reloads 34 -> ~24 and inst -40 net of the per-route seed, roi 27276 -> ~25.5K | failed | — |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261218T145621618692-4c7c8803 |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 9 |
| compile_rate | 66.67% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 83.33% |
| model_profile_rate | 44.44% |
| model_rounds | 9 |
| backend | gem5 |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 40.00% |
| tagged_trials | 5 |
| delta_effective_compute_util | +0.02149 pp |
| delta_roofline_efficiency | +0.15466 pp |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 1 |
| regression_responses | 1 |
| regression_response_rate | 100.00% |
| effective_eval_count | 6 |
| precheck_calls | 10 |
| precheck_caught_errors | 1 |
| syntax_retry_count | 3 |
| compile_fail_rate | 25.00% |
| compile_fail_count | 2 |
| source_audit_rejections | 1 |
| functional_fail_count | 0 |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 32 |
| logged_calls | 32 |
| agent_prechecks | 10 |
| agent_profiles | 7 |
| agent_restores | 2 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 0.8 |
| hypothesis_profile_hit_rate | 0.4 |
| complete_loop | False |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 5.725 |
| evaluation_s | 45.66 |

## Profile calls

- diff_runs × 4 (model requests 4)
- get_hotspot_pcs × 3 (model requests 3)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
