# AKO-Sim · mapping_small

**29,323 → 29,148 ROI cycles** · 1.0060×

qoder | glm-5.4 | mcp

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261218T101504604677-f3bbdcc8 | baseline | 29323 | — |
| 20261218T103700486555-4cb53453 | [committed_insts] 按 experts-base 收缩 16 专家块的行/列循环上界并去掉恒真的有效性分支：内层迭代 16->4，预计指令约 -100 条、取指约 -0.5KB、周期 -1000~-1500 | 29415 | yes |
| 20261218T103925711113-c95e1515 | [ifetch_bytes] 路由循环 2 倍展开：去掉一半的计数递增/比较/回边及其重复取行，预计指令 -100、取指 -0.5~1.5KB、周期 -500~1500；内存访问次数不变，重载 +2~4 | 33612 | no |
| 20261218T104038142173-3f309ab7 | [MemRead] warp 循环收缩到 ceil(length/chunk) 个有效 warp（本负载 8->2），每个空 warp 省掉约 4 次栈重载（~37 周期/次）和 ~15 条指令的取行；预计 MemRead -24、指令 -90、取指 -0.4KB、周期 -1200~1600，代价一次额外除法 9 周期 | 30774 | yes |
| 20261218T104719135699-ac77cb90 | [committed_insts] 路由循环改为携带 routes/inverse 指针的 iter_args，每个有效路由省 2 条地址计算指令；预计指令 -40~-80、取指 -0.2~0.5KB、周期 -200~-800，重载 +1 | 29148 | yes |
| 20261218T104909124054-16fd9a1a | [committed_insts] 直方图循环改为携带 routes 指针的 iter_args，每轮少 1~2 条地址计算指令（51 轮）；预计指令 -50~-100、周期 -100~-400、取指 ±0.3KB | 29148 | no |
| 20261218T105021309536-62193c3e | [roi_cycles] 直方图循环软件流水化：当前轮加载的 routes 值留到下一轮计数，有效性分支和 counts 地址不再等待 routes 加载；有效路由的暴露加载链 2->1，预计周期 -1500~-3500，指令 +30~60，取指 +0.2~0.5KB，加载次数不变 | 33238 | no |
| 20261218T105106887537-e4628be9 | [committed_insts] 按 experts-base 收缩 16 专家块的行/列循环上界并去掉恒真的有效性分支：内层迭代 16->4，预计指令 -100~-160、读突发 -40、周期 -800~-1500（对齐偏移可能带来 ±1k 噪声） | 27639 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261218T104719135699-ac77cb90 |
| evaluations | 8 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 75.00% |
| model_profile_rate | 75.00% |
| model_rounds | 8 |
| backend | gem5 |
| invalid_request_rate | 16.67% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 57.14% |
| tagged_trials | 7 |
| delta_effective_compute_util | +0.00170 pp |
| delta_roofline_efficiency | +0.00234 pp |
| effective_eval_count | 8 |
| precheck_calls | 12 |
| precheck_caught_errors | 4 |
| syntax_retry_count | 4 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 0 |
| functional_fail_count | 0 |
| trajectory_sha256 | 7cbc916b8b75bfe927eb5c7aba36cafb586491ae2ee7519440fe80f77e64df3d |
| fixed_shape_fastest | 20261218T105106887537-e4628be9 |
| fixed_shape_fastest_cycles | 27639 |
| final_source_matches | True |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 41 |
| logged_calls | 41 |
| agent_prechecks | 12 |
| agent_profiles | 12 |
| agent_restores | 4 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 0.7142857142857143 |
| hypothesis_profile_hit_rate | 0.5714285714285714 |
| complete_loop | False |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 2.897 |
| evaluation_s | 42.498 |

## Profile calls

- get_hotspot_pcs × 6 (model requests 6)
- diff_runs × 5 (model requests 5)
- list_actions × 1 (model requests 1)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.

The 27,639-cycle candidate failed the independent 33-expert check and is excluded. The joint build is reported separately.
