# MinorCPU 周期统计接口

配套补丁为 [minor-counters.patch](../backends/gem5/minor-counters.patch)，基于 AME_gem5 的 6677b2c8f6e76363050427009d47c5481f9e53bf。已打补丁的源码树直接增量编译。在相同提交的干净副本，进入 AME_gem5 目录后执行以下步骤。本机脚本 scripts/local-env.sh 提供 SCons 和 Python 开发依赖，其他环境需自行配置。

```sh
git apply --check ../AKO4ALL/backends/gem5/minor-counters.patch
git apply ../AKO4ALL/backends/gem5/minor-counters.patch
source scripts/local-env.sh
scons build/RISCV/gem5.opt -j2 --ignore-style --linker=gold --limit-ld-memory-usage
```

## 口径

仅针对一个线程、有独立 Matrix FU 的当前目标。每项来自 system.cpu 下同名累计计数器，后端对各 ROI 的结束与开始快照求差后相加。多段 ROI 间的宿主处理不计入。cmodel 模板保留同名字段，不能提供时保留 null。旧二进制从原有字段照常解析，缺少四项中的任一项时 get_stall_breakdown 返回 unsupported。

| 按优先级互斥分类 | 定义 |
|---|---|
| ame_busy_cycles | Matrix FU 在推进有效操作。排除已到输出端的等待和空泡，包括最终可能被冲销的执行工作 |
| mem_wait_cycles | 无发射，提交队首指令已在 LSQ 且结果未返回 |
| dep_stall_cycles | 无发射，实际尝试发射时记分牌拒绝 |
| fetch_starved_cycles | 无发射、Execute 输入空、Fetch2 未阻塞且输入队列空，排除流重定向 |
| other_or_active_cycles | ROI 总周期减以上四项。含其他活动、未细分停顿和流水线未唤醒的时间 |

另有 ame_overlap_cycles，为矩阵 FU 与整数 ALU、乘法或除法 FU 同时推进的周期，已包含在矩阵忙周期内。仅靠四项互斥分类不能推算并行度。缺失重叠计数时 hybrid_overlap_ratio 仍为 null。

矩阵活跃率与重叠率分别以忙周期和重叠周期除以 ROI 总周期。tile_efficiency 为主单元理论工作周期除以该单元忙周期，分母为零或缺失时返回 null。搬运算子没有 transfer 忙周期，不拿矩阵时长替代。ame_matmul 采用每 16 周期一条 4×4×4 乘加的 8 ops/cycle 假设。该值含配置等额外开销影响，不代表物理阵列利用率。

## 同一 ELF 对照

| perf | 旧周期 | 新周期 | 取指空 | LSQ 等待 | AME 忙 | 依赖等待 | 其他 | 其中矩阵与标量重叠 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| mapping_small | 29462 | 29462 | 1119 | 1330 | 112 | 118 | 26783 | 20 |
| expand_tail | 80632 | 80632 | 4294 | 2035 | 32 | 592 | 73679 | 4 |
| sf_row | 732490 | 732490 | 43766 | 6305 | 112 | 2970 | 679337 | 27 |
| ame_matmul | 19747 | 19747 | 828 | 239 | 2304 | 17 | 16359 | 49 |

使用固定布局，在未改统计的模拟器保存 ELF 后，将相同 ELF 和反汇编用于新模拟器的 run_perf。四项的动态指令分类、ROI 周期与输出均一致。未归类比例较高，不能从取指字节份额或未归类周期直接得出取指停顿比例。
