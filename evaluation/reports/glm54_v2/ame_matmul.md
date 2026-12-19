# AKO-Sim · ame_matmul · accepted_best

**19,747 → 18,764 ROI cycles** · 1.0524×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261218T145907762566-bea3db92 | baseline | 19747 | — |
| 20261218T145953970193-d237dce8 | [committed_insts] hoist loop-invariant msettyp x3, asettyp and shared B tile load out of the tile loop: AME ops per tile 7 -> 5, scalar setup removed, expect ~247 -> ~140 insts and ifetch scaled likewise, roi 19747 -> ~12K | failed | — |
| 20261218T150032582394-f670681c | [committed_insts] share one msettyp-typed matrix as the descriptor source for the A load, shared B load and result move (all i32 4x4): AME ops per tile 7 -> 5, expect ~247 -> ~215 insts, ifetch scaled, roi 19747 -> ~17K | failed | — |
| 20261218T150442633505-9955a2fc | [committed_insts] 将 scf.for 计数循环改为指针推进的 do-while（scf.while 的 AME 体置于条件区、底部 bne 判断），去掉每 tile 的计数器 addi 与上限比较，b 指针经 iter_args 携带免去每 tile 重建；每 tile 动态指令约 15 条降至约 12-13 条，预计 ROI 指令 247->约 205，周期 19747->约 16500-17000。 | 19747 | no |
| 20261218T150706410146-fb5d580e | [committed_insts] 主循环展开 4 路，每 4 tile 一轮迭代，将每 tile 的 4 条标量循环开销（a/out 指针 addi、倒计数 addi、bnez）摊薄为 10 条/4 tile；余数 tile（tiles%4）走原 scf.for 路径，语义与全域 1..256 保持一致。tiles=16 时预计 ROI 指令 247->约 215，周期 19747->约 17500。 | 19070 | yes |
| 20261218T150831353816-c21d9417 | [committed_insts] 主循环展开由 4 路改为 8 路，每 8 tile 一轮迭代，每 tile 标量循环开销从 2.5 条降至 1.25 条；按上轮实测每条标量约 42 周期估算，预计 ROI 指令 225->约 213，周期 19070->约 18600。 | failed | — |
| 20261218T150912219695-ba0c33db | [committed_insts] 主循环展开 8 路（已修正每轮步长为 128 个 i32 元素 = 8 tile），每 tile 标量循环开销从 2.5 条降至 1.25 条；预计 ROI 指令 225->约 213，周期 19070->约 18600。 | 18764 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261218T150912219695-ba0c33db |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 7 |
| compile_rate | 100.00% |
| audit_rate | 71.43% |
| functional_rate | 80.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 100.00% |
| model_profile_rate | 42.86% |
| model_rounds | 7 |
| backend | gem5 |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 3 |
| hypothesis_hit_rate | 66.67% |
| tagged_trials | 3 |
| delta_effective_compute_util | +0.06792 pp |
| delta_roofline_efficiency | +0.06792 pp |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 0 |
| regression_responses | 0 |
| regression_response_rate | unavailable |
| effective_eval_count | 4 |
| precheck_calls | 10 |
| precheck_caught_errors | 3 |
| syntax_retry_count | 3 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 1 |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 27 |
| logged_calls | 27 |
| agent_prechecks | 10 |
| agent_profiles | 6 |
| agent_restores | 3 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 0.6666666666666666 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 0.312 |
| evaluation_s | 19.121 |

## Profile calls

- get_hotspot_pcs × 3 (model requests 3)
- diff_runs × 3 (model requests 3)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
