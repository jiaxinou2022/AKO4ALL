# AKO-Sim 使用与迁移

## 本地运行

在 Linux 或 WSL 的 AKO4ALL 根目录使用 Python 3.10+，安装 requirements.txt 中的依赖。默认从上一级目录读取 ame-optimized-kernels、toolchains 和 AME_gem5，可用 AKO_DEPS_ROOT 指向相同布局的目录。构建从受信任的 candidate 脚本开始，脚本和 driver 摘要见目标包。无需改动依赖仓库。路径和实测版本见 [基线记录](baseline_inventory.md)。

```bash
python3 -m interfaces.cli target-info --target ame_current --topic pitfalls
python3 -m interfaces.cli eval --task demo --workload mapping_small \
  --src ../ame-optimized-kernels/kernels/moe --hypothesis '固定原始输入建立基线'
python3 -m interfaces.cli runs --task demo
python3 -m interfaces.cli profile --task demo \
  --json '{"action":"get_isa_mix","run_id":"替换为上一步返回的编号"}'
python3 evaluation/trace_analyzer.py --task demo --accept-best
python3 -m pytest -q
```

一项任务固定一个 target、backend 和 workload。现有 workload 为 mapping_small、expand_tail、sf_row、rmsnorm。RMSNorm 使用 evaluation/workloads/rmsnorm 中的独立 MLIR。MoE 可传包含两个 MLIR 文件的目录，或单独传 get_fused_mapping.mlir 或 expand_to_fused.mlir，另一文件从受信任工程补齐。请在自己的副本里修改。复现[最佳候选](../evaluation/reports/mapping_small.patch)可执行以下命令。

```bash
mkdir -p runs/repro
patch -o runs/repro/get_fused_mapping.mlir ../ame-optimized-kernels/kernels/moe/get_fused_mapping.mlir < evaluation/reports/mapping_small.patch
python3 -m interfaces.cli eval --task demo --workload mapping_small \
  --src runs/repro/get_fused_mapping.mlir --hypothesis '[instructions] 减少空行扫描和除法'
```

每次评测都在 runs/任务/编号/ 下归档源码、构建日志、ELF、kernel.dis、功能结果、perf/stats.txt、metrics.json、capabilities.json 和 summary.json。AKO_RUNS 可重定向根目录。操作记录在任务目录的 trajectory.jsonl，无任务的请求记到 global。命令失败会输出 JSON 并返回非零退出码。三阶段分别检查指令及受信任 ROI、正常与变换输入的完整输出字节、周期仿真完整输出。误差按原始字节，坐标为含 32 字节头的偏移，relative 分母至少为 1。可显式设置 AKO_FUNCTIONAL_CPU=minor 兼容无 Atomic 的配置，这将使用慢路径做功能验证，见 functional_path。默认 Atomic 不自动回退。静态规则和变换输入用于发现绕过，不能替代不可信代码隔离。只在可信工程内执行。

## Profile 口径

请求包含 action 与 run_id。get_isa_mix 统计 ROI 内动态提交的指令类别占比，Matrix 分类不覆盖所有矩阵访存。get_memory_hierarchy 返回 DRAM 读写字节、取指字节、突发和行命中数。get_stall_breakdown 在当前平台返回 unsupported。diff_runs 增加 base_run_id，按当前减基线返回差值。只有配置一致才允许比较。

get_hotspot_pcs 和 get_pipeline_window 共享局部缓存。例如 `{"action":"get_hotspot_pcs","run_id":"ID","roi":"mapping","start_cycle":0,"cycles":4096,"top_k":8,"max_bytes":8192,"auto_reprofile_if_missing":true}`。默认第一段，sf_row 可选 expand 或 sf。start_cycle 从该段起点算，最多采集 50000 周期。缺 trace 且未授权时只返回 trace_required。重跑执行完整 ELF，仅在指定时间段启用 Exec。gap_cycles 是距前一执行事件的间隔，不能当成该指令独占的延迟。优先 DWARF，当前 MLIR 没有调试行时回指 kernel.dis。JSON 结果默认 8192 字节，top_k 默认 20，超限标记 truncated。

有效利用率按有效工作量除以周期和对应单元峰值。Roofline 效率取计算、最少搬运两种理想周期的较大值除以实测周期。bound_type 是模型预测的限制，只有同步和延迟计数超过半数周期才报告 sync_or_latency_bound。实测带宽含取指，分母采用 DRAM 12.8 B/cycle。mapping 的 39 条有效路由各计两次更新，另计 5 个前缀，最少字节包含输入和全部输出。搬运类按输出字节计工作量。跨类型利用率不可直接横比。峰值假设集中在 TODO_CONFIRM。没有测得的忙周期、Tile 效率和重叠率保留 null。

## 1. 接入新 ISA 或混合 Target Pack

复制 targets/ame_current 到新 ID。按 targets/_schema 同步填写三个 YAML。声明计算单元、带宽层、峰值单位、扩展列表、允许与禁止正则、内联汇编、输入及 ROI 的调用顺序。更新 docs/INDEX.md 和相应主题。工具链的 build 指向新包匹配的构建脚本，脚本在 project 下运行，读取 AME_KERNEL_SOURCE_DIR、AME_DRIVER_SOURCE、AME_DEPS_ROOT、AME_BUILD_DIR。编译器参数、链接布局和 ABI 由该脚本与已固定的 driver 一起管理，受信任文件修改后需人工复核再更新 SHA-256。当前 gem5 适配器要求与现有 bare-metal guest 协议及 PcCountTracker 兼容。新 ISA 需要真实编译器和模拟器支持，仅增加扩展声明不会启用硬件。

新增 evaluation/workloads/ID/workload_spec.json，填好计量单位、有效工作量、最低字节、容差、ROI 名称。golden_ref 指向受信任 Python 模块和函数，接受 spec、seed 并返回输入与期望输出字节。复用同类 MoE 场景时参考 moe.py。用 target-info、混合包测试、原始候选和错误候选核验。

## 2. 接入 cmodel

实现 backends/cmodel/backend.py 的六个方法，替换 counter_mapping.yaml 中已确认的键，更新 capabilities。保留未提供项的 null。build 返回归档 ELF 与反汇编，verify_functional 在 run_perf 之前独立验收。parse_summary_metrics 返回 ROI 范围的 CanonicalMetrics，单位为周期、字节和比例。parse_detailed_trace 使用归档目录、窗口参数和显式授权，返回 items。需要独立留出复验时再实现 accept(elf_path, workload_spec, seed)。注册表已有 cmodel，使用 --backend cmodel 切换。参考 tests/test_pipeline.py 的 MockModel，骨架本身不会产生模拟结果。

## 3. 接入客户端或无头循环

```bash
python3 scripts/setup_agent.py --client all --dry-run
python3 scripts/setup_agent.py --client qoder
python3 scripts/check_qoder_mcp.py
```

默认只改项目内的技能链接和 Qoder 的 .qoder/settings.local.json。脚本实测 Python 导入，WSL 中自动检查 wslpath 往返映射并使用 wsl.exe 桥接，超时设为 300000 ms。若客户端就在 Linux 内，使用 --no-windows。自检走配置中的真实命令，握手、列出六个工具并调用目标信息和预检。独立运行服务可用 python3 -m interfaces.mcp_server。

Windows Qoder CN 桌面端实测需用户级连接器和技能副本。对专用会话，可在上述 setup 命令追加 --desktop-home /mnt/c/Users/你的用户名/.qoder-cn --model glm-5.4，在同一个工作区新建会话。只在已选定该模型的实验中设置 --model。完成后同一命令追加 --remove-desktop 可撤回匹配的桌面端连接器与技能副本。用户级变更作用于所有工作区，无此参数时只写项目。不同名的现有配置保留。技能真值源为 skills/ako-sim-opt/SKILL.md。

六个工具为 get_target_info、precheck_kernel、eval_kernel、query_profile、list_runs、restore_run。用相同 task_id 归档全程，候选放在 candidates/ 或 runs/任务/work/，仅操作声明的 MLIR 文件。每次编辑后先 precheck --task T --src F，再 eval 并指定 --parent 父编号。restore --task T --run best --dest F 也支持 baseline 或成功编号。默认 8 次有效计时包含基线，AKO_EFFECTIVE_EVALS_LIMIT 可在启动前设置。语法及构建失败单独计数，连续 5 次失败后先恢复。分析命令可加 --final-source F 核验最终文件。

取指占比过半或无 L1 且总带宽利用率低于 30% 时，结合取指与延迟检查实际瓶颈。参见 [硬件说明](../targets/ame_current/docs/hardware_constraints.md)。用 python3 scripts/sync_gem5_constraints.py 路径/perf/config.ini 检查差异，确认后加 --write 同步。diff_runs 的 pct_change 为百分数，负数代表周期下降。asm.json 保存各函数内存访问位置，静态大小按链接后机器码统计，栈帧取各函数最大值。expand 包括分发和两条静态路径。热点次数仅覆盖选定窗口。

轨迹的 invocation_source 由实验启动环境声明，MCP 另记握手客户端。命令行自治客户端应仅在实际模型调用进程中设置 AKO_INVOCATION_SOURCE=agent_autonomous、AKO_CLIENT、AKO_MODEL 和 AKO_ORIGIN=model。离线回放、工具自检独立记录。precheck_usage_rate 要求同一路径和源码哈希一致，parent_diff_rate 要求实际父版本与查询一致，hypothesis_profile_hit_rate 还要求假设标签对应的计数下降。审计记录无法独立认证模型身份。A/B 说明见 [实验协议](../evaluation/ab_protocol.md)。

## 独立边界复验

见[通用验收协议](BENCHMARK_V2.md)。--check-boundaries 与 --accept-best 都会验收基线和按周期排序的候选，包含留出、回归、优先边界和保护构建。正式恢复使用 accepted_best，best 只供搜索。

复现本轮选定的两份补丁可在仓库根目录执行以下命令，使用新的任务名。

```bash
mkdir -p candidates/reproduce
for pair in mapping_small:get_fused_mapping expand_tail:expand_to_fused; do
    case_id=${pair%:*}
    file=${pair#*:}.mlir
    patch -o "candidates/reproduce/$file" "../ame-optimized-kernels/kernels/moe/$file" < "evaluation/reports/glm54_p0p1/$case_id.patch"
done
for case_id in mapping_small expand_tail; do
    python3 -m interfaces.cli eval --task "repro-$case_id" --workload "$case_id" --src candidates/reproduce --hypothesis '复核联合版本的周期与输出'
    python3 -m evaluation.trace_analyzer --task "repro-$case_id" --check-boundaries --final-source candidates/reproduce
done
```
