# mapping_small 单因子验证

2026-12-18 · ame_current · gem5 Minor · 任务 p0-single

**两种写法都没有超过原始基线。** 同样要跳过 4 行中的 2 个空行，收缩上界比保留循环再分支少用 5,622 周期。此前 CLI 的 28,536 周期包含三项改动，不能归功于收缩上界这一项。

| 指标 | 原始候选 | 仅收缩上界 | 仅在行内判断 |
|---|---:|---:|---:|
| ROI 周期 | 29,323 | 29,667 | 35,289 |
| 相对基线 | — | +1.17% | +20.35% |
| 退休指令 | 2,237 | 2,121 | 2,269 |
| IntAlu | 1,596 | 1,493 | 1,510 |
| MemRead | 256 | 241 | 374 |
| MemWrite | 317 | 319 | 317 |
| 取指字节 | 32,576 | 33,024 | 37,376 |
| 数据字节 | 4,204 | 4,092 | 5,372 |
| 静态代码字节 | 890 | 906 | 898 |
| 最大栈帧字节 | 320 | 320 | 320 |
| 静态 Spill / Reload | 26 / 29 | 28 / 29 | 26 / 33 |

## 实验和解释

两个变体均从同一份归档源码独立生成，只动前缀和回写。上界版用 ceil(min(experts − base, 16) / 4) 限制行数。分支版重用历史 B3 的改法，保留四次行循环和 carry，只跳过整行无效的列循环。均通过指令审计、两组 Atomic 输入和 Minor 输出核对。驱动、链接、布局规则和输入不变。三次运行按表中顺序为 20261218T100836892020-66218ff8、20261218T100908571492-0ac22b3a、20261218T100912811397-5ff7357f。

上界版少了 116 条退休指令和 15 条读指令，但静态体积多 16 B，动态取指多 448 B。指令数预测成立，周期预测未成立。分支版少了 86 条 IntAlu，读指令却增加 118 条。对完整 35,289 周期窗口调用 get_hotspot_pcs，后续路由循环里的 ld t4, 8(s0) 和 ld s4, 120(s1) 各执行 39 次。只有后者有 Folded Reload 标注，静态分析准确关联到该 PC。静态重载数包含函数尾声恢复。不能将每条加载都当成溢出，也无法由事件间隔精确分配停顿周期。

## 环境核对和复现

原有 8 项测试在改动前全部通过。Windows Qoder CN 通过 wsl.exe 进入 Ubuntu。MCP、CLI 和 gem5 启动脚本使用 /usr/bin/python3，pytest 使用 ~/micromamba/envs/ml-py312/bin/python 并设置 PYTHONPATH=/usr/lib/python3/dist-packages。预检将源码字节送入 ../toolchains/buddy-0.1.7/bin/buddy-opt - -o /dev/null，仅 parse 和 verify。config.ini 的 funcUnits3 为 opLat=9、issueLat=9。汇编中能看到 addi sp, sp, -320 和 8-byte Folded Reload。

直接复核基线 perf/stats.txt 前两次快照，system.mem_ctrl.dram.bytesRead::total 从 218868 到 253232，bytesInstRead::total 从 217984 到 250560，bytesWritten::total 从 3707 到 6123。净数据读 1788 B、写 2416 B，取指占 32576 / 36780 = 88.57%。system.cpu.commitStats0.numInsts 从 6070 到 8307，committedInstType::total 从 6078 到 8317。分类合计 2239 和退休指令 2237 分开报告。IntMult 14，IntDiv 45，Matrix 三类合计 4。

从仓库根目录执行，任务名须未使用。输出保留在 runs 下，不计入模型实验。

```bash
python3 -m interfaces.cli eval --task factors-new --workload mapping_small --src ../ame-optimized-kernels/kernels/moe --hypothesis baseline
python3 -m evaluation.single_factor factors-new
```
