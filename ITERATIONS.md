# Iteration Log

<!--
Per-iteration template (copy when adding a new iter entry under "## Iterations"):

### Iter N — Short title

- **Hypothesis:** Why this change is expected to help
- **Changes:** What was modified
- **Bench:**
  - Compiled: True/False
  - Correct: True/False
  - Runtime: ___ ms (median), ___ ~ ___ ms (min ~ max)
  - Speedup: ___x (median), ___ ~ ___x (min ~ max)
- **Analysis:** Why it worked or failed
- **Next:** What to try next

Append one row per iter to the Summary table below.
Status values: improved / no-change / regression / failed.
-->

## Summary

| Iter | Title | Speedup(median) | Runtime(median) | Status |
|------|-------|---------|--------------|--------|

## Iterations

## AKO-Sim · mapping_small · 2026-12-14

本地 CLI，固定输入，按完整输出字节验收。基线 29,323 cycles。详见 [试跑报告](evaluation/reports/mapping_small.md)。

| 轮次 | 假设与更改 | ROI cycles | 观测与决策 |
|---|---|---:|---|
| 1 | 只对无效路由写 -1，去掉 inverse 的全量初始化 | 33,953 | 写入减少 156 B，但取指增加 5,632 B，耗时回退，继续收缩循环 |
| 2 | 前缀扫描跳过尾部空行 | 28,964 | 相对上一轮少 149 条指令，保留改动并检查除法 |
| 3 | 对二次幂对齐走掩码路径，其余保留除法 | 28,536 | IntDiv 占比从 2.153% 降至 1.918%，保留最佳补丁 |

三轮均通过编译、审计与精度检查。第三轮追加不同路由输入复验通过。该结果仅覆盖当前小用例，尚未验证全部形状。

## Windows Qoder CN · GLM-5.4 高 · mapping_small · 2026-12-14

[配对报告](evaluation/reports/glm54/pair.md) · [候选原文与评测数据](evaluation/reports/glm54/pair.json)

两组原始基线均为 29,323 cycles、2,237 条指令。目标为减少周期。运行目录分别为 runs/glm54-mapping-A 和 runs/glm54-mapping-B。

| 轮次 | A 组旧版反馈 | B 组新框架反馈 |
|---|---|---|
| 1 | 按 token 分段减少除法，循环类型不符，编译失败 | 主动查询热点后改用归纳变量，35,715 周期。IntDiv 占比下降，指令数增加 232，取指多 6,400 B，回退到基线 |
| 2 | 补循环类型，替换块未闭合，编译失败 | 尝试跳过空行，条件块未闭合，编译失败 |
| 3 | 补齐分段循环，42,345 周期、2,558 条指令 | 补齐空行判断，35,289 周期、2,269 条指令，取指多 4,800 B |

基线和两组各自最快候选均通过独立输入检查。保留原始基线。两组都未取得实际加速。后续可对比同算法不同循环布局的取指压力。此表和前一节手工 CLI 试跑分开计分。

## AKO-Sim P0/P1 · 2026-12-18

- [单因子](evaluation/reports/p0_single_factor_check.md)两种跳空行写法分别多用 344 和 5,966 周期，原始版本保留。
- [Qoder 自治轨迹](evaluation/reports/glm54_p0p1_autonomous.md)两项各完成 8 次有效计时。mapping 行列收缩组合版 27,639 周期，在 33 专家时非法写入。假设增加每块 16 元素上限可安全保留收益，修正版实测 29,896 周期，故选择第 4 个指针递推候选。
- 预计指针递推和对齐尾部搬运共同构建可保留两项收益。联测分别为 29,125 和 24,366 周期，留出及额外边界逐字节通过。使用报告中两份补丁，原始算子工程保持不变。

## 2026-12-18 · 通用验收 v2

复核已有 MoE 联合构建，增加本地 RMSNorm 前向 ABI。历史 33 专家非法写在快筛被拒，故障注入的额外读取虽通过输出比较，仍被保护构建拒绝。MemRead 总量减少 15，额外访问由地址日志确认。见[记录](evaluation/reports/benchmark_v2/README.md)。

## 2026-12-18 · optimizer v2

- 承接 15088ea。改动前全量 pytest 为 27 项通过。验收入口是 evaluation/benchmark/gate.py 的 status 与 validate，core/run_store.py 的 eligible 用于选择同配置父版本，interfaces/service.py 的 _eval 和 _invoke 分别负责落盘和返回。清单是 evaluation/workloads/*/suite.yaml。sf_row、rmsnorm 均已存在。
- 从 core/asm_analyzer.py、profiler_service.py、precheck.py 追踪诊断，原有目标文档包括 INDEX、hardware_constraints、ame_isa、companion_isa、interop_and_sync、pitfalls。原构建依赖上游 scripts/build.sh 和 kernels/moe/link.ld，Atomic 快筛之前由 backends/gem5/backend.py 的 _config 做文本替换。已增加 mlir_idioms，示例通过 precheck_kernel、Buddy 降级及 RISC-V 对象生成。
- 同级 AME_gem5 有可用增量构建与本地依赖。先完成框架、固定布局和 AME 基线，再改 Minor 统计。旧二进制保留为 build/RISCV/gem5.pre-ako.opt。测试用同一组已编译 ELF 跨模拟器比较。
- 假设固定地址后相同内核单测与联测相差不超过 4 周期。实测两项都为 0。另做变量重命名对照，预期动态指令、取指和周期全部持平。v2-fixed-mapping_small 的 e9b970d8 与 eedef7eb 的 diff_runs 全部差值为 0，提示汇编未变。对照实验不计入自治轨迹。
- sf_row 在 v2-sf 的保护检查中未捕获标记，日志止于 499999000 tick，整次 Atomic 仿真需要 2693402000 tick。保留失败凭据。改用单独受哈希约束的长用例窗口，v2-sf-long 通过跨形状、独立输入和受保护缓冲区检查。
- Windows Qoder CN 使用 GLM-5.4 高在 glm54-v2-expand 和 glm54-v2-mat 自主运行。先后完成 6 和 4 次有效计时，独立验收与发布复测采用 4c7c8803 和 ba0c33db。两项几何平均 1.7638×，同源码四项 1.3281×。完整轨迹、漏查轮次及限制见 [v2 复盘](evaluation/reports/glm54_post_benchmark_review.md)。保留旧候选目录，当前源码另存 candidates/accepted_v2。

## 2026-12-19 · optimizer v3

- 假设寄存器分配后的汇编能在仿真前识别 v2 四次整寄存器搬运故障，同时避免将语法、源码审计、功能错误混为一类。16 份快照回放检出 4/4，10 个有效版本与 M22 无误报，E24 在源码审计定位到第 144 行。
- 直接父版对比揭示 E20 相对 E16 多 3,792 周期，E26 少 12,975 周期。保留十项计数及作用域明确的知识卡片。没有重新搜索或替换已验收内核。
- 7、8、9 块及 16 块对照共 21 次。M22 在 8、9 块超时，16 块确认漏写后 512 B。b_only 和 M24 均通过。47 项测试全部通过。详见 [验收报告](evaluation/reports/optimizer_v3/README.md)。

## 2026-12-19 · Windows Qoder CN / GLM-5.4 高 · v3 自主优化

- 沿用 v2 起点，两项各至多 8 次有效计时。57 次 MCP 调用均由桌面端发起。glm54-v3-expand 的 E25 为 22,804 周期，glm54-v3-mat 的 M16 为 12,773 周期。两项在 v2 实际使用的 6 次和 4 次计时内已达到最优。基线和候选均通过独立验收及发布复测。
- 相对 v2，指定输入周期分别减少 16.40% 和 31.93%。矩阵在 4 个附加规模均提速。搬运用跨行搬移再修复，8 个附加形状有 7 个变慢，保留为特定输入候选，未替换 v2。
- 正式失败从 6 次降到 1 次，但矩阵两路展开仍出现 i32 元素数与字节数混用。自动父版反馈完整，显式 diff_runs 仅覆盖 3/10 次成功修改，严格流程审计未通过。详见 [对比报告与实测源码](evaluation/reports/glm54_v3/README.md)。

## 2026-12-28 · RA CModel · Windows Qoder CN / GLM-5.4 高

- 独立搜索每项 3 次有效计时。展开用 RVV 复制和清零，6,109 → 3,670 → 2,935 步。两版搜索结果的字节对齐声明不完整，补一次 GLM 修正复测后仍为 2,935 步，验收只采用修正版。
- 矩阵乘提升共享 B、展开行列，14,263 → 2,973 → 2,700 步。向量广播两次预检失败后恢复，采用标量方案。
- 联合发布复测通过。展开短行 1 和 7 字节各增加 57 步，后续优先检查短行分支。计量限于 KmhSoc 启动至空闲的模型步。[实验报告](evaluation/reports/glm54_cmodel/README.md)

## 2026-12-28 · KmhSoc 原生 Ztt、PPMU 与多核实验

- 两次预实验定位 A 行距错误。修复后 Windows Qoder 的 GLM-5.4 在两个独立会话完成 3 项任务、9 次计时。矩阵 C 的 429 步版本验收失败，回退到 444 步并增加 8H+1 块检查。
- 矩阵 D 四核 730 → 431 → 427 步。同 ELF 单核、双核、四核分别为 632、465、427 步。单核展开 2,942 → 1,997 → 1,250 步，但 16 字节短行退化 70.8%。保留独立候选。
- [实验及复验数据](evaluation/reports/glm54_soc/README.md) · [经验与陷阱](targets/ra_cmodel/docs/experience.md) · [运行指南](docs/RA_SOC.md)

## 2026-12-28 · RA Target Pack 经验检索

- 为 get_target_info 增加按 workload 和 profile 筛选的经验及关键词查询。预检报错时返回匹配的 Buddy 示例。保留卡片 ID 用于后续复盘。
- [回放与用法](docs/RA_SOC.md#target-pack-经验检索)记录了 9 条已知语法失败的匹配情况。尚未通过新 GLM 会话测量重试率变化。

## 2026-12-28 · CModel 编译器诊断与硬件手册检索

- 从本机 TableGen 声明、lit 测试和验收源码构建语法库。268 个示例独立验证通过。9 条历史失败均命中，12 条新语法和类型错误验证修复代码。
- 41 张硬件文档卡按目标分流，19 张归档。原始 BM25 命中 12/15，加入三个别名后命中 15/15。保留重排接口，后续用独立查询验证。
- 89 项回归通过。[验收与重建](evaluation/reports/knowledge/README.md) · [检索报告](evaluation/reports/knowledge/retrieval_probe_report.md)

## 2026-12-28 · GLM-5.4 检索与诊断对照

- 八个 Windows Qoder 独立会话，24 次计时。按每任务三次有效计时对齐，语法与类型预检失败从 5/14 降至 3/27，任务内同类重复从 2/5 降至 0/3。三个现场错误均在下次预检通过，样本不足以区分两种诊断的独立效果。
- 第 7 组矩阵 730 → 434 → 423 步。第 4 组展开 2,942 → 1,183 → 1,144 步，但 16–31 字节全部退化。第 2 组 1,229 步版本在 17–31 字节输出错误，复核改取 1,981 步版本。默认候选保持不变。
- [对照报告与改进优先级](evaluation/reports/glm54_rag/README.md) · [同预算统计](evaluation/reports/glm54_rag/metrics.json)

## 2026-12-28 · CModel v2 检索过滤与短行门控

- 七条历史主动检索已回放。SoC 矩阵任务名返回三条适用经验，展开向量访存不再召回 Ztt 加载。vector.extractelt 经 Buddy 确认为未知操作，重定向到两个已验证模板。
- 63 B 主桶和 7、24、48、64 B 保护桶完成真实测试。历史 1,183 步样本因 24 B 退化 78.9% 被拒。按长度分派先到 1,180 步，随后优化短尾和行首地址，最终 1,144 步，24 B 为 993 步。漏拷贝负例在 17 B 计时前被拒。
- 103 项回归通过。68 个额外行宽全部正确，16 B 比基线增加 4 步，其余 67 项提速。[报告与验证样本](evaluation/reports/cmodel_p0/README.md)

## 2026-12-28 · Windows Qoder GLM-5.4 展开短行复测

- 四个独立会话各完成三次有效计时。首轮两个通过，另外两个收到反馈后分别修复了 24 B 和 7 B。七条显式检索中召回 runtime 专用经验或矩阵相关误匹配的查询从四条降到零条。
- 主形状最快 1,170 步。第 4 组为 1,180 步，24 B 为 1,105 步，16–31 B 平均较基线少 19.9%。四组在 17 B 仍慢 47.3%–56.9%。保留默认候选，建议先增加 17 B 性能反馈。
- [实验报告、检索回放、独立复测与入选源码](evaluation/reports/glm54_short/README.md)
