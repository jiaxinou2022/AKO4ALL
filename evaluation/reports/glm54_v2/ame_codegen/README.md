# AKO4ALL · 四次 AME 代码生成失败的根因与预检方案

2026-12-19 · GLM-5.4 v2 轨迹复核 · 本机 Buddy 0.1.7 / LLVM 24.0.0git · gem5 MinorCPU

**判定**　GLM 写出的四份 MLIR 均通过验证，但改写让仍需保留的矩阵状态同时充当会被覆盖的目的操作数。LLVM 寄存器分配后留下了 7 条物理寄存器 `COPY`，XAME 后端为保存描述符和数据，将它们展开成合计 18 条 `mss.1r` 和 18 条 `mls.1r`。AKO4ALL 的构建检查或反汇编审计拒绝了这些序列。**证据支持“可避免的 MLIR 写法触发了后端的高成本复制策略”**。未发现解析错误、LLVM 崩溃或错误编译的证据，四个失败版也没有完成数值验收。

**最重要的修正**　上一份[失败分类](../failure_analysis.md)把“共享 B 的实际收益”列为未知。独立实验已将它与外提其他配置分开。只外提只读 B 的配置和加载，矩阵复制为 0，16 个 tile 从 **19,747 降至 15,954 周期（−19.21%）**，已通过独立验收和发布复测。这个结果属于新增对照实验，不计入 GLM 原始成绩。

[重放证据与诊断输出](evidence.json) · [只外提 B 的实验补丁](b_only.patch) · [离线预检原型](../../../ame_codegen_probe.py) · [回归测试](../../../../tests/test_ame_codegen_probe.py)

## 1. 四个失败点是怎样产生的

E、M 分别对应 [expand_tail](../expand_tail.jsonl) 和 [ame_matmul](../ame_matmul.jsonl) 的调用步骤。E28、E30 均从 E26 改起，M5、M7 均从 M3 改起。下表是各目标函数的静态计数，M 表示矩阵寄存器，ACC 表示累加器。

| 版本 | MLIR 中的变化 | XAME 状态保存前的物理 COPY | 保存后的整寄存器存 / 取 | 拦截位置 |
|---|---|---|---:|---|
| E26 `4c7c8803` | 沿 token、slot、block 传递矩阵状态 | 无 | 0 / 0 | 父版通过 |
| E28 `9d3f1f13` | 删除状态链，块循环反复使用 `%zero_matrix` | M0 → M1 | 1 / 1 | 构建断言 |
| E30 `80ce388e` | 每条路由新建 `%route_zero`，仍在块循环外 | M0 → M1 | 1 / 1 | 构建断言 |
| M3 `bea3db92` | 分别初始化 A、B、输出和 ACC | 无 | 0 / 0 | 父版通过 |
| M5 `d237dce8` | 同时外提共享 B 和其他矩阵配置 | ACC0 → ACC1、M0 → M3、M2 → M3 | 14 / 14 | 审计拒绝 `mgettyp`，PC `0x80030044` |
| M7 `f670681c` | 用同一个 `%typed` 初始化两次加载和一次结果搬运 | M0 → M1、M0 → M2 | 2 / 2 | 审计拒绝 `mgettyp`，PC `0x8003002c` |

### 为什么合法的 SSA 会生成栈拷贝

1. **MLIR 到 LLVM IR。** 原始和降级后的代码里没有显式的 `mgettyp`、`mss.1r`、`mls.1r`。`ame.msettyp` 返回的是带状态的矩阵值。多个操作共享标量 `%dtype` 没有这个问题，共用 `msettyp` 的返回值则需要检查它是否还会被使用。
2. **两地址约束。** [加载](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVInstrInfoXAME.td#L564)和[结果搬运](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVInstrInfoXAME.td#L682)将结果寄存器绑定到第一个输入。若加载后还要使用原值，直接在原寄存器上改写会破坏后续使用。LLVM 的 `two-address-instruction` 阶段引入虚拟复制，后续阶段能消去其中一部分。
3. **物理复制与普通溢出可区分。** 四个失败版进入 `riscv-xame-state` 前的 `ZTT_SPILL_* / ZTT_RELOAD_*` 伪指令均为 **0**，但仍有表中的物理 `COPY`。这次若只提示“寄存器压力过高，减少展开”，就会错过真正需要改动的状态依赖。只数早期虚拟复制也会误报，M3、M5、M7 两地址处理后都是 5 条，最终分别留下 0、3、2 条。
4. **保存策略。** [RISCVXAMEState.cpp](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVXAMEState.cpp#L214) 对未被消去且不满足别名条件的复制建立栈对象，先保存源，再恢复到目的寄存器。[ACC 路径](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVXAMEState.cpp#L142)还须暂存和恢复借用的 M 寄存器。原始 `COPY` 在这个阶段已被处理，因此不能仅凭 [copyPhysReg 的 M→M 分支](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVInstrInfo.cpp#L650)推断最终会得到单条 `mmov.m.m`。

上述源码链接指向本机同级 LLVM 源码树。实际行为依据在用的 `buddy-llc` 逐阶段输出判定，未假设该预编译二进制与本机源码提交一一对应。

## 2. 九组拆分实验

这些变体只用于编译归因，均运行到带 `-verify-machineinstrs` 的汇编生成。除单独验证的 B 版本外，没有用它们推断功能正确性或性能。

### M5　共享 B 和外提目的状态是两个不同的改动

从 M3 分别移动配置，其他部分保持原结构。

| 独立改动 | 物理 COPY | `mss.1r` / `mls.1r` |
|---|---:|---:|
| 只外提 A 的初始矩阵 | 1 M | 1 / 1 |
| 只外提输出的初始矩阵 | 1 M | 1 / 1 |
| 只外提 ACC 的 `asettyp` | 1 ACC | **12 / 12** |
| 只外提 B 的地址、配置和加载 | 0 | **0 / 0** |
| 外提 A、输出和 ACC，B 留在循环内 | 2 M + 1 ACC | **14 / 14** |

单独移出 ACC 配置就复现了 14 对存取中的 12 对。移出 A、输出和 ACC，完全不复用 B，也能复现全部 14 对。`mmulacc.2d` [绑定的是 ACC 输入](../../../../../llvm-project/llvm/lib/Target/RISCV/RISCVInstrInfoXAME.td#L841)，加载好的 B 作为只读乘数，可以跨迭代保持。这个区别决定了模型下一步应该保留哪部分改动。

### M7　一份矩阵状态供三个目的操作数使用

`matmul.mlir` 第 25、26、28 行把 `%typed` 作为两次 `mls.rm` 和一次 `mmov.m.a` 的第一个操作数。先只拆出输出配置，物理复制由 2 降至 1。再将 B 拆出，使 A、B、输出各有自己的 `msettyp`，降到 0。两步分别产生 1 对、0 对整寄存器存取。**可以共享类型参数，不要默认共享会被改写的目的矩阵。**

### E28 和 E30　状态应该在哪一层传递

- **E28** 第 119 行使用整个外层循环共用的 `%zero_matrix`。只恢复最内层 block 的 `iter_args/yield` 后，复制从块循环体移到入口附近，仍剩 1 对。下一路由还会用到初始状态。已验证通过的 E26 将状态贯穿三层循环，未产生复制。
- **E30** 第 122 行使用每条路由新建的 `%route_zero`。同样只恢复 block 状态传递后，复制降为 0。因为这次初始状态不需要跨路由保留。这只证明消除了目标指令，新增的每路由初始化开销尚未评测。
- 两次违规序列都出现在 `ame_expand_generic` 的 64 B 整块路径。63 B 性能输入下这个循环执行 0 次，构建规则仍检查整份汇编。原始[代码生成检查](../../../../../ame-optimized-kernels/kernels/moe/check_codegen.py#L27)以源码字符串为条件，两个版本的其他函数仍保留 `%token_state`。因此预警应直接查看汇编，并区分“整个内核受审计”和“当前输入会执行”。

## 3. 用完整评测验证一条修复建议

在独立任务 `ame-copy-review-NH7jHmwY` 中，以与 M3 完全相同的源码和配置重建基线。假设只外提 B 后，物理复制为 0，动态读从 34 降到 19，提交指令约 217，ROI 约 17,000 周期。保留 AME 所有权检查和合法域 `tiles=1..256`，在获得所有权后加载只读 B，循环内独立构造其余状态。

| 指标 | 基线 `5777f82f` | 只外提 B `38c3377f` | 差值 |
|---|---:|---:|---:|
| ROI 周期 | 19,747 | 15,954 | −3,793 |
| 动态读指令 | 34 | 19 | −15 |
| 提交指令 | 247 | 219 | −28 |
| AME 指令 | 112 | 97 | −15 |
| AME 忙周期 | 2,304 | 1,824 | −480 |
| 取指字节 | 23,552 | 18,816 | −4,736 |

基线和实验版各通过 13 项独立验收检查、13 项发布检查，原计时 ELF 复测结果一致。包含边界、单块回归、独立输入及指定样本的缓冲区保护检查。相较 GLM 最终八路版 18,764 周期，实验版少 2,810 周期。两者是不同改法，尚未验证叠加收益。[实验补丁](b_only.patch)相对仓库原始 `evaluation/workloads/ame_matmul/matmul.mlir` 生成，未替换已采用的候选。以上为合成输入的模拟结果。

## 4. AKO4ALL 应该怎样反馈

### 立即可用的离线原型

在 AKO4ALL 根目录执行以下命令，可重放 M7 的诊断。原型支持单个 `matmul.mlir` 或 `expand_to_fused.mlir`，不链接、不仿真、不写入任务预算。

```bash
python3 -m evaluation.ame_codegen_probe runs/glm54-v2-mat/*f670681c/source/matmul.mlir
```

[原型](../../../ame_codegen_probe.py)对同一份源码字节进行 MLIR 验证、源码审计、Buddy 降级和 LLVM 汇编生成，按函数统计整寄存器存取并对照 ISA 清单。只在同一函数中同时出现两类整寄存器存取且存在受限指令时发出 `warning`。`no_match` 仅表示未命中该模式。源码行来自启发式匹配，只用于建议，无法代替编译器的 SSA 使用关系分析。

**回放结果**　16 个原始评测快照中，4 个目标版本全部告警，10 个有效计时版本和 M22 漏写版均未命中，E24 提前在源码审计停止。对进入代码生成的 15 份源码，本次单遍本地调用耗时约 59–212 ms，包含验证和审计，不含 Python 启动。样本来自已知案例，不能视作通用准确率或稳定延迟保证。

### 建议接入顺序

| 优先级 | 具体位置 | 反馈与验收 |
|---|---|---|
| P0 | [服务的评测失败分支](../../../../interfaces/service.py#L257) | 构建失败时读取已生成的 `build/*.s`，审计拒绝时结合 `kernel.dis` 和原 PC。保留 `failed_stage`、原错误与父版，新增 `diagnostic.kind=ame_register_transfer`。E28/E30 应提示代码生成，M5/M7 应保留指令审计原因 |
| P0 | [显式预检入口](../../../../interfaces/service.py#L324) | 在语法通过和源码审计之后提供可选的汇编检查，复用[正式构建参数](../../../../backends/gem5/special.sh#L17)。首版只告警。不要让评测内的二次验证再跑一次完整探针。缓存键至少包含源码哈希、工具版本、目标、参数和审计清单 |
| P1 | [轨迹分析](../../../trace_analyzer.py#L83)和[预算统计](../../../../core/run_store.py#L51) | 按诊断类型单列代码生成受限次数，避免把 E28/E30 当成语法错误。若增加独立 `attempt_kind`，同步更新[schema](../../../../core/trajectory.schema.json#L108)、预算和公开轨迹。保留旧记录，告警不得算作有效计时 |
| P1 | [目标提示](../../../../targets/ame_current/docs/ame_isa.md)与优化技能 | 加入三个可执行建议。传递已加载的矩阵状态，目的矩阵使用独立配置，优先外提只读共享 B。相同函数连续两次出现同一模式时，提示恢复父版并试单因素改动 |

给模型的第一屏应包含**函数、汇编证据、可能相关的源码行、下一步改法和复验条件**。以下为建议文案，未接入线上 MCP。

> **M5 · ame_matmul**　生成了 14 对整寄存器存取，并出现 `agettyp`。先检查第 27、28、30 行的 ACC、A 和输出目的状态。将三者配置留在循环内，只外提第 22 行加载的只读 B 及其依赖。复验目标为整寄存器存取归零，随后执行正式审计和逐字节检查。
>
> **M7 · ame_matmul**　第 25、26、28 行重复使用 `%typed`，生成了 2 对整寄存器存取。保留共享标量类型值，为 A、B、输出分别生成矩阵状态。先确认两对存取均消失。
>
> **E28 / E30 · ame_expand_generic**　第 119 / 122 行加载使用循环外矩阵，生成了 1 对整寄存器存取。E28 恢复父版的完整状态链。E30 可先在 block 循环传递上轮 `%tile`，再查汇编。63 B 输入不会进入整块循环，避免以静态拷贝数估算这条路径的动态收益。

### LLVM 侧的后续工作

保留现有审计。若要优化后端，可针对“仅需描述符且旧载荷可证明无用”的复制，研究在目的寄存器重新建立配置。先证明描述符、有效数据、累加器、状态寄存器与别名语义均保留，再做 LLVM 回归测试。四例不足以证明可以把所有物理 `COPY` 统一改为一条寄存器移动。

## 5. 复核方法

从四个失败版、两个原父版和新增 B 实验版的 MLIR 重新降级，七份汇编均与各自归档逐字节相同。可用下列命令复查 M7，其他算子换为对应 `.ll` 和函数名。只打印目标函数的中间表示，避免把大段编译日志发送给模型。

```bash
export AME_DEPS_ROOT="$(realpath ..)"
source ../ame-optimized-kernels/scripts/env.sh
buddy-llc runs/glm54-v2-mat/*f670681c/build/matmul.ll \
  -mtriple=riscv64 -mattr=+m,+a,+f,+d,+c,+xame,+xame-gem5 \
  -align-all-functions=6 -align-loops=16 -target-abi=lp64d \
  -code-model=medium -verify-machineinstrs -filetype=asm \
  -filter-print-funcs=ame_matmul \
  -print-before=two-address-instruction -print-after=two-address-instruction \
  -print-before=riscv-xame-state -print-after=riscv-xame-state -o /dev/null
```

[evidence.json](evidence.json) 的 `replay` 收录编译对照、物理复制原文和指令计数，`probe_replay` 收录 16 次离线诊断，`b_only` 收录独立测量与验收摘要。原始运行目录及完整中间表示留在本机。
