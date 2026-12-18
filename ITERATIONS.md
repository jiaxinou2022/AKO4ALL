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
