# AKO-Sim · expand_tail

**67,265 → 24,366 ROI cycles** · 2.7606×

qoder | glm-5.4 | mcp

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261218T101510503153-644fdb66 | baseline | 67265 | — |
| 20261218T102133155729-1204b8df | [committed_insts] 尾声按 16 位成对处理：补零尾声 189->~95、复制尾声 234->~117 次迭代（窗口内），预计指令约 -1000、取指约 -13 KB，ROI 周期预计减少 15-25k（每次迭代约 100 周期）。风险：i16 访存代码生成/对齐。 | 68550 | no |
| 20261218T102326749332-d4052cda | [committed_insts] 去掉奇偶保护，尾声循环每次处理 2 字节（alignment=1）：补零 189->~95、复制 223->~112 次迭代（窗口内），预计指令约 -1000、取指约 -12 KB，周期预计减少 15-20k。风险：奇数地址的 16 位非对齐访问是否被目标支持。 | failed | — |
| 20261218T102516839750-82ceaf74 | [roi_cycles] 两个字节尾声循环 2 路展开，迭代次数减半（窗口内补零 189->~95、复制 234->~117），访问次数不变；预计周期减少 10-20k（若代价来自每次访存则收益接近 0），取指约 -8 KB，指令约 -400。 | 46735 | yes |
| 20261218T102631586076-3392dc01 | [roi_cycles] 尾声循环 4 路展开（剩余 2 字节对和奇数字节单独处理），迭代次数再减半：复制 117->~59、补零 95->~48，预计周期再减 8-10k；循环体增大约 1 行取指，单次迭代成本可能略增。 | 34191 | yes |
| 20261218T102931576438-2322c628 | [MemRead] 复制尾声改为对齐 8 字节加载：头部按源地址对齐（<=7 次字节访问），中间每次迭代 1 次 alignment=8 的 i64 加载替代 4 次 lbu，尾部不足 8 字节按字节复制；读取范围严格在行内。预计加载次数约降至 1/4，复制尾声周期约从 20k 降到 8-10k。 | failed | — |
| 20261218T103016808047-cd82ee65 | [MemRead] 复制尾声改为对齐 8 字节加载：头部按源地址对齐（<=7 次字节访问），中间每次迭代 1 次 alignment=8 的 i64 加载替代 4 次 lbu，尾部不足 8 字节按字节复制；读取范围严格在行内。预计加载次数约降至 1/4，复制尾声周期约从 20k 降到 8-10k。 | 27847 | yes |
| 20261218T103138648203-5379fdfa | [MemWrite] 补零尾声改为按目标地址对齐的 8 字节零存储：头部 <=7 字节逐字节，中间每次迭代 1 次 alignment=8 的 i64 存储，尾部不足 8 字节逐字节；写入范围严格在行内。预计补零循环迭代 45->~8，周期减少 2.5-3k。 | 26661 | yes |
| 20261218T103308435084-abdd55ca | [MemRead] 复制尾声剩余字节（<8 字节，源地址已 8 字节对齐）改为对齐的 i32/i16 加载加逐字节存储，串行加载次数最多从 7 次降到 3 次；预计窗口内剩余字节循环 36 次迭代降到约 20 次，周期减少 1-1.5k。 | 24366 | no |
| 20261218T103421392797-4d316161 | [roi_cycles] 复制字循环 2 路展开（每次迭代 16 字节，奇数个字用单字循环收尾），迭代 42->~21，每次迭代节省一次回分支取指（约 58 周期），预计周期减少 1-1.5k；循环体增大约 2 行，取指略增。 | 24370 | no |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261218T103308435084-abdd55ca |
| evaluations | 10 |
| compile_rate | 90.00% |
| audit_rate | 100.00% |
| functional_rate | 88.89% |
| acceptance_rate | 100.00% |
| acceptance_checks | 1 |
| profile_rate | 100.00% |
| model_profile_rate | 70.00% |
| model_rounds | 10 |
| backend | gem5 |
| invalid_request_rate | 7.14% |
| saved_timing_runs | 1 |
| hypothesis_hit_rate | 57.14% |
| tagged_trials | 7 |
| delta_effective_compute_util | +0.02319 pp |
| delta_roofline_efficiency | +0.16686 pp |
| effective_eval_count | 8 |
| precheck_calls | 18 |
| precheck_caught_errors | 8 |
| syntax_retry_count | 8 |
| compile_fail_rate | 0.00% |
| compile_fail_count | 0 |
| source_audit_rejections | 1 |
| functional_fail_count | 1 |
| final_source_matches | True |
| trajectory_sha256 | efe723b224ba66676bd487122dd310ab4d67ae493f60cab4762b7d431ed38c0c |

## Autonomy audit

| Metric | Value |
|---|---|
| all_calls_autonomous | True |
| autonomous_calls | 47 |
| logged_calls | 47 |
| agent_prechecks | 18 |
| agent_profiles | 14 |
| agent_restores | 2 |
| precheck_usage_rate | 1.0 |
| parent_diff_rate | 1.0 |
| hypothesis_profile_hit_rate | 0.5714285714285714 |
| complete_loop | True |
| mcp_peers | ['qoder-desktop-mcp-host'] |
| syntax_s | 1.443 |
| evaluation_s | 48.277 |

## Profile calls

- get_hotspot_pcs × 7 (model requests 7)
- diff_runs × 7 (model requests 7)

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. Model profile rate excludes automatic comparisons. A hit means a tagged metric fell versus the declared parent or the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
