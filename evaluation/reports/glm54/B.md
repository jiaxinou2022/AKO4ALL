# AKO-Sim · mapping_small

**29,323 → 29,323 ROI cycles** · 1.0000×

qoder-cn | glm-5.4 | cli

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261214T071656099273-5ab21886 | Baseline with published candidate and unchanged driver | 29323 | — |
| 20261214T072147287407-27a4bfbe | [div 强度削减] 预期减少 cycles：散布循环内每个有效 token 的 divui i,k（按运行时 k 做 64 位除法）改为循环归纳的减法/选择，只在进入循环前除一次，消除约 50 次多周期除法停顿；访存次数、无效路由处理、写入顺序与输出不变，指令数基本持平 | 35715 | — |
| 20261214T072312272108-ac969cff | [instructions] 预期减少指令数（进而降低 roi_cycles）：前缀和回写内层按行先判断 row_base+base 是否已超过 experts，整行越界的行直接跳过 4 次 col 迭代；experts=5 时 16 次内层迭代降为 8 次，每次约 25 条指令；行 carry 仍逐行累加，部分有效的行保留逐列判断，AME 前缀和、starts/ends/cursors 写入值与顺序不变 | failed | — |
| 20261214T072502172329-79351a39 | [instructions] 第2轮修正版（补上 scf.if %row_valid 的右括号，大括号配平）：前缀和回写内层按行先判断 base+row*4 是否已超过 experts，整行越界的行跳过 4 次 col 迭代；experts=5 时 16 次内层迭代降为 8 次，每次约 25 条指令，预期减少指令数并降低 roi_cycles；行 carry 仍逐行累加，部分有效的行保留逐列判断，写出的值与顺序不变 | 35289 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261214T071656099273-5ab21886 |
| evaluations | 4 |
| compile_rate | 75.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 2 |
| profile_rate | 100.00% |
| model_profile_rate | 33.33% |
| model_rounds | 3 |
| backend | gem5 |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 0.00% |
| tagged_trials | 1 |
| delta_effective_compute_util | +0.00000 pp |
| delta_roofline_efficiency | +0.00000 pp |

## Profile calls

- get_hotspot_pcs × 1 (model requests 1)
- diff_runs × 2 (model requests 0)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
