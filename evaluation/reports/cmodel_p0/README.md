# CModel v2 · 检索过滤和展开短行门控

2026-12-28，基于 `cmodel` 分支 `e55e78b`。复用[八轮 GLM-5.4 实验](../glm54_rag/README.md)的查询和候选，使用真实索引、Buddy 和 KmhSoc StandardV1。此次由 Codex 通过统一 CLI 执行，修复版为手写验证样本。未重新调用 GLM，不能据此估计新一轮模型的错误率。

**两项 P0 均通过验证。** 七条历史查询不再出现先前的四类误召回。展开的 1,183 步版本在 24 B 上退化 78.9%，被拒绝晋升。按行宽分派后，最终候选在 63 B 上达到 1,144 步，24 B 上为 993 步。五个计时桶全部比基线快。

## 1　历史查询回放

| 历史输入 | 旧结果 | 新结果 |
|---|---|---|
| 第 1 组按 hardware 查 `ame_matmul` | TLB、DMA、PPMU | hart_scaling、ztt_batch、ztt_stride |
| 第 5 组未先声明算子，查 `ame_matmul` | runtime 专属 scalar_b 居首 | 前三条均为 SoC 矩阵经验 |
| 第 4 组展开向量访存 | Ztt 加载居首 | RVV 宽度、RVV 连续访存 |
| 第 4 组带上下文的 `vector.extractelt` | 对齐、memref 两项 | 明确返回旧名无效，并提供 vector.extract、llvm.extractelement 示例 |
| 第 4 组带上下文的 `llvm.load` | 对齐、load、prefetch | 只返回 llvm.load 模板 |

[全部七条原查询、前后 ID 和返回状态](search.json)覆盖了四个开放检索的会话。第 5 组的目标信息请求只带目标，后续按完整算子名确定任务。另测中文“矩阵优化”“复用 B”“展开向量访存”、错误运行模式、未知 Op、显式背景查询和非法元数据。SoC 的两个矩阵查询均不含 scalar_b，runtime 下首位均为 scalar_b。

- 服务端优先读取已评测任务的目标快照，未评测任务保存首次绑定。任务 ID 不变时拒绝覆盖目标、算子或运行模式。未绑定的目录查询按服务端配置模式和工作负载锚点过滤。显式查询和自动经验共同遵守运行模式与硬件单元子集约束。
- 21 张 CModel 手册卡、1 张公共卡和 7 张经验卡已打标，包含额外的 rvv_runtime。默认过滤硬件背景卡。显式 `include_background=true` 或命中机制关键词才开放背景解释，返回 BACKGROUND_ONLY 标记，仍须满足单元和模式限制。19 张归档卡不入索引。
- 精确操作名绕开 BM25，按已验证模板、旧名重定向、同方言近似建议的顺序返回。新增 6 个整数向量操作和 2 个 LLVM 元素操作的示例。[编译复核](compiler.json)共 194 个声明、157 个有示例的操作、276 个通过本机 buddy-opt 的片段。解析通过不保证后端能生成许可指令，候选仍需完整审计。
- 原有测试夹具补齐了必填元数据，Ztt 查询显式使用 soc4，soc1 不再期望收到多核经验。没有跳过原有测试。

## 2　展开的真实门控结果

使用 SoC 模式下单核运行的 `expand_tail`。主形状固定 3 个 token、top-2、63 B，沿用 seed 42 以及[历史基线](../../../candidates/accepted_cmodel/expand_to_fused.mlir)。所有数字均为启动至空闲的模型步数，越低越好。

| 版本 | 主桶 63 B | 7 B | 24 B | 48 B | 64 B | 晋升结果 |
|---|---:|---:|---:|---:|---:|---|
| 基线 | 2,942 | 965 | 1,414 | 1,481 | 1,883 | 初始最佳 |
| [第 8 组原版](../glm54_rag/sources/glm54-rag-8/expand_to_fused.mlir) | 1,183 | 949 | **2,530** | 1,137 | 1,087 | 保护桶拒绝 |
| 保留 32 B，增加 16 B 分支 | 1,180 | 920 | 1,105 | 1,134 | 1,084 | 晋升 |
| 16–19 B 使用短标量尾部 | 1,180 | 920 | 993 | 1,134 | 1,084 | 通过，主桶持平 |
| [复用行首指针](expand_to_fused.mlir) | **1,144** | **920** | **993** | **1,098** | **1,048** | 晋升并通过发布复测 |
| 最终版相对基线 | −61.1% | −4.7% | −29.8% | −25.9% | −44.3% | 主桶加速 2.57× |

[五桶原始计数、三组差值和验收摘要](verification.json) · [公开调用轨迹](trace.jsonl) · [配置](../../workloads/expand_tail/suite.yaml)

- 正确性优先。先验证快速输入、原有回归和 14 种行宽 × 3 种分布的 42 个边界输入，再进行主桶计时。额外回放[第 2 组的漏拷贝版本](../glm54_rag/sources/glm54-rag-2/expand_to_fused.mlir)，在 width_17_sequential 报输出不匹配，没有创建 perf 或保护桶计时目录。轨迹里紧接着的一次 diff_runs 因该版本无计时结果返回错误，未计入性能比较。
- 双重门槛。增加至少 10 步，且超过父版 5% 或基线 10% 才触发，24 B 桶的基线上限收紧为 8%。百分比用未舍入值判定。以计划 B3 的 ≥10 公式为准。基线必须采全。主桶相对父版明显退化且同时慢于基线与最佳时可跳过保护桶，标记为主桶拒绝。
- 1,183 步样本保留完整源码和计数，返回 `shape_bucket_regression`、`rvv_short` 和修复提示。此时 `restore best` 实测返回 2,942 步基线，显式指定被拒版本 ID 仍能恢复和继续修改。它不能作为正式验收或发布对象。首次修复以被拒版本为父版，24 B 相对父版减少 56.3%，相对基线减少 21.9%。
- **代表宽度无法保证整个区间无退化。** 首次修复虽然五桶通过，17 B 却从 763 增到 1,124 步。进一步把 16–19 B 分开处理，17 B 降至 755 步。最终版另用 [2,3,width]、shuffled、seed 97 复测 1–67 和 4,096 共 68 个行宽，全部正确。67 个提速，仅 16 B 从 677 到 681（+4 步，+0.59%）。补充扫描的输入与正式计时不同。
- 基线和最终版各通过 49 项独立验收及 49 项发布复测，发布时主计时一致。源码仅归档在本报告旁，未替换原有默认候选。未配置分桶的算子沿用原有计时流程。验证器或测试集指纹变化后，历史结果可用只读 archived_trial 统计，不能直接晋升。

## 3　复核入口

全套 pytest 共 **103 项通过**。其中 [检索测试](../../../tests/test_cmodel_retrieval_gates.py) 9 项，[门控测试](../../../tests/test_shape_bucket_gate.py) 5 项。下列命令在仓库根目录执行，真实模拟需要本地已配置的工具链和 SoC runner。

```bash
python3 -m pytest -q
python3 tools/check_knowledge.py
export AKO_RA_PROFILE=soc4
python3 -m interfaces.cli target-info --target ra_cmodel --workload expand_tail --task expand-check
python3 -m interfaces.cli search-knowledge --task expand-check --query 'vector.extractelt'
python3 -m interfaces.cli search-knowledge --task expand-check --query 'SPM bank 冲突'
```

重新实测时按[技能说明](../../../skills/ako-sim-opt/SKILL.md)使用新 task，依次复制基线、第 8 组原版、本目录修复版至同一候选路径，逐轮预检、评测并显式传入前一轮 run_id。该三步复核省略中间调优版本，因此父版差值与完整轨迹不同。
