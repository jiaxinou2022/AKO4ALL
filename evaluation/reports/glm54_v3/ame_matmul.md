# AKO-Sim · ame_matmul · accepted_best

**19,747 → 12,773 ROI cycles** · 1.5460×

qoder | glm-5.4 | mcp

Auto parent coverage 1.0 · no-op 0 · regression responses 0/0

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261219T133925538325-75ca2ce9 | baseline | 19747 | — |
| 20261219T134030733309-ccd806f5 | [ame_insts] 仅提升只读 B 的 msettyp+mls.rm 出循环并以 iter_args 携带，A/输出/ACC 保持在循环内；每 tile 少 1 条 mls.rm 及其 dtype 配置，预期 ame_insts 112->96、store_load_pairs==0，ROI 预期下降约 15-20% | 15954 | — |
| 20261219T134418638868-7638a10e | [committed_insts] 用 scf.while 指针迭代替代计数循环，去掉每 tile 的 addi 计数器，每 tile 12->11 条指令，预期 committed_insts 219->约203，ROI 约 -7% | 15903 | yes |
| 20261219T134512454677-c81cc0ff | [ame_insts] 把上一轮 lhs/tile/res 作为下一轮 mls.rm/mmov.m.a/mzero.2d.acc 的类型种子经 while iter_args 携带，msettyp×2+asettyp 提到循环外；每 tile 8->5 条矩阵指令，预期 ame_insts 97->约81、ROI 约 -30% | 12773 | — |
| 20261219T134832776652-46731e44 | [committed_insts] while 循环体展开 x2（两 tile 共用指针/计数更新），迭代内用前一结果链式作类型种子，不增加栈存取；每 2 tile 少 1 条 addi 和 1 条 bnez，预期 committed_insts 171->约155、ROI 约 -2% | failed | — |
| 20261219T135026349414-d36d6179 | [roi_cycles] 把 A 的 mls.rm 提到 mzero.2d.acc 之前（两者无依赖），指令数不变；若矩阵加载可与清零重叠则每 tile 省约 100 周期（-12%），若矩阵单元串行则持平 | 12773 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261219T134512454677-c81cc0ff |
| ranking | accepted_best |
| validation | passed |
| validation_reason | released |
| evaluations | 6 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 83.33% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 40.00% |
| model_profile_rate | 33.33% |
| model_rounds | 6 |
| backend | gem5 |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 1 |
| hypothesis_hit_rate | 50.00% |
| tagged_trials | 2 |
| delta_effective_compute_util | +0.70783 pp |
| delta_roofline_efficiency | +0.70783 pp |
| noop_eval_count | 0 |
| auto_parent_diff_coverage | 100.00% |
| regression_hints | 0 |
| regression_responses | 0 |
| regression_response_rate | unavailable |
| effective_eval_count | 5 |
| precheck_calls | 13 |
| precheck_caught_errors | 5 |
| ame_register_transfer_count | 0 |
| codegen_warning_count | 1 |
| syntax_retry_count | 5 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 1 |
| final_matches_accepted | True |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 28 |
| logged_calls | 28 |
| agent_prechecks | 13 |
| agent_profiles | 4 |
| agent_restores | 3 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 0.5 |
| hypothesis_profile_hit_rate | 0.0 |
| complete_loop | False |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 1.879 |
| evaluation_s | 24.926 |

## Profile calls

- diff_runs × 2 (model requests 2)
- get_hotspot_pcs × 2 (model requests 2)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
