# 在 AKO4ALL 上运行 RA CModel

下文为默认 runtime 模式。原生 Ztt、PPMU 与四核协同请见 [SoC 模式](RA_SOC.md)。

`ra_cmodel` 目标使用发行包 v1.0.0 的 `ra_cmodel/model/operator_testing.md` 裸机接口。
`KmhSoc` 使用默认 StandardV1 配置，启动单个 hart，执行 RV64 ELF。
这个入口可在缺少 `soc` 子模块的源代码包上独立构建。没有运行整机 RTL、Linux/QEMU 或另附的 SystemC Fast 演示程序。

## 构建

在 WSL 的 AKO4ALL 根目录执行。需要 Python 3、项目依赖、宿主 C++ 编译器、CMake、Ninja 和已有的 Buddy/LLVM 工具链。
本机 CMake 与 Ninja 来自 micromamba。自备这两个工具时可跳过第一行。

```bash
export PATH="$HOME/micromamba/envs/tilelang-riscv-x86/bin:$PATH"
export AKO_CMODEL_ROOT="$(realpath ../RA_Cmodel-ra-hl28-systemc-fast-v1.0.0/ra_cmodel)"
bash backends/cmodel/build_runner.sh
```

可通过 `AKO_CMODEL_BUILD` 改变默认的 `runs/cmodel-build/build`，使用绝对路径并在 MCP 进程传递相同设置。
默认并发为 5，可设置 `AKO_BUILD_JOBS`。CMake 只构建自定义宿主目标，关闭依赖 SoC 的 Python 固件测试与两个第三方模块的警告即错误选项。
模拟器源码和硬件手册留在仓库外。

`../toolchains/` 下应有 `buddy-0.1.7` 和 `llvm-24.0.0git-v0.1.7`。若工具链位于其他目录，可通过 `AKO_DEPS_ROOT` 指向同时含工具链与仓库的父目录。
适配器输入通过 `targets/ra_cmodel/toolchain.yaml` 中的 SHA-256 固定，运行时再绑定模拟器二进制摘要。修改后端后需审核并更新摘要，另开实验任务。

## 流程

```bash
task="ra-expand-$(date +%s)"
file=targets/ra_cmodel/kernels/expand_to_fused.mlir
args=(--task "$task" --target ra_cmodel --workload expand_tail)
python3 -m interfaces.cli target-info "${args[@]}"
python3 -m interfaces.cli precheck "${args[@]}" --src "$file"
python3 -m interfaces.cli eval "${args[@]}" --src "$file" --backend cmodel --hypothesis baseline
python3 -m evaluation.trace_analyzer --task "$task" --accept-best
```

优化前将基线复制到 `candidates/` 下单独文件，保留文件名。MCP 的目标查询、预检、评测三种调用须带 `target_id=ra_cmodel`，评测还须带 `backend=cmodel`。省略参数沿用原 gem5 工作流。每个算子用独立任务，比较时传真实父版 ID。工具轨迹示例见[自主实验](../evaluation/reports/glm54_cmodel/README.md)。

| 工作负载 | 文件与入口 | 语义 |
|---|---|---|
| expand_tail | expand_to_fused.mlir，ako_kernel(x, mapping, experts, out, n, k, width) | n × k 个唯一目标行，另外 3 行按负专家标记补零。原始字节逐个比对 |
| ame_matmul | matmul.mlir，ako_kernel(a, b, out, tiles) | 连续 4×4 i32 矩阵共享 B，逐元素检查原格式输出 |

两个函数返回 i64 零表示成功。指针位于 2 MiB SPM，基址 0x10000000，缓冲区首地址按 64 字节对齐。行间无填充，字节行的向量访存需显式 `<alignment = 1>`。代码和请求位于 1 MiB TCM，基址 0x0c000000，预留 64 KiB 栈。驱动以 WFI 结束。
输入来自原有生成器，主机仅组装独立参数区和缓冲区，参考答案不传给客体。输出毒值、只读输入和缓冲间隔均纳入检查，保护复验会改变地址布局和毒值。它能检测分配窗口内的残留越界写，无法证明所有越界读和写后恢复均不存在。总用量超出 SPM 安全窗口或超出一千万步的用例会报错。现有套件未覆盖契约内所有形状组合。

## 手册与计量

依据《BDLv1-mini 硬件与编程手册》第 3 页及第 41 页，标称频率 500 MHz，VLEN 256 位，排除 e64 向量元素，矩阵规范为 Ztt v0.7。新目标只开放经审计的 RV64IM 与整数 RVV 子集。
原 `ame_matmul` 是工作负载名称，i32 输入不属于该手册列出的原生矩阵输入类型。本次保留原始精度，不使用 gem5 AME 编码。尚未接入原生 Ztt、DMA、多核同步或设备 PPMU。

排序值为启动至空闲的 `runtime.step()` 调用次数，包括固定驱动。指标 `performance.model_steps` 与兼容字段 `roi_cycles`、发布摘要的 `cycles` 数值相同，`timing_unit=model_steps`。不得换算实际耗时或与 gem5 ROI 周期相除。退休数由模型的 hart 0 提供。热点为每步开始时的 PC 采样，不能解释为逐指令退休次数或停顿原因。未知利用率、峰值、带宽与停顿不作估算。
