# AKO-Sim · mapping_small

**29,323 → 29,323 ROI cycles** · 1.0000×

qoder-cn | glm-5.4 | cli

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261214T071802749634-49404288 | Baseline with published candidate and unchanged driver | 29323 | — |
| 20261214T072221383689-91a3c65d | [cycles] 把分发循环里每个有效路由一次的 64 位 divui(i,k) 改成按 token 分段的两层循环（每个 warp 块只做 2 次除法，段内 i 仍按原顺序递减，token 直接由段号得到）；Minor 上 64 位除法约 65 周期停顿，51 次合计约 3000 周期，预期 ROI 周期减少约 2500-2900，指令数约增加 200，输出顺序、无效路由跳过和写入值完全不变。 | failed | — |
| 20261214T072346267480-daf65e6f | [roi_cycles] 修复上轮编译错误（外层 scf.for 缺少末尾的 : i64 循环类型标注，归纳变量被推断成 index），内容不变：按 token 分段的两层循环取代分发循环内每条有效路由一次的 64 位 divui(i,k)，每个 warp 块只做 2 次除法；Minor 上 64 位除法约 65 周期停顿，51 次约 3000 周期，预期 ROI 周期减少约 2500-2900，指令数约增加 200，写入顺序和结果不变 | failed | — |
| 20261214T072443174530-1bbbcc50 | [roi_cycles] 完整修正版：上轮替换区 170-197 含 has_work 的右花括号而新块漏掉了它，现补回；外层 scf.for 补上 : i64。内容仍是按 token 分段的两层循环取代分发循环内每条有效路由一次的 64 位 divui(i,k)，每个 warp 块只做 2 次除法；Minor 上 64 位除法约 65 周期停顿，51 次约 3000 周期，预期 ROI 周期减少约 2500-2900，指令数约增加 200，写入顺序和结果不变 | 42345 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261214T071802749634-49404288 |
| evaluations | 4 |
| compile_rate | 50.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 0.00% |
| model_profile_rate | 0.00% |
| model_rounds | 3 |
| backend | legacy |
| invalid_request_rate | unavailable |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 0.00% |
| tagged_trials | 1 |
| delta_effective_compute_util | +0.00000 pp |
| delta_roofline_efficiency | +0.00000 pp |

## Profile calls

No profile calls.

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
