# Minor 1 GHz 的收益估算

从 perf/config.ini 提取，功能单元的 opLat 和 issueLat 均按 CPU 周期计。每周期最多发射 2 条。指令和数据端口直连 16 B 的 membus，无 L1/L2。fetch1FetchLimit 为 1，fetch1LineWidth 配置值 0 在 Minor fetch1.cc 中取系统行宽 64 B。

| 类别 | 延迟 | 发射间隔 | 如何估算 |
|---|---:|---:|---|
| IntAlu，两单元 | 3 | 1 | M 条额外独立运算至少占用 ceil(M/2) 个发射周期，串行依赖更贵 |
| IntMult | 3 | 1 | 注意循环归纳变量的依赖 |
| IntDiv | 9 | 9 | 去掉 N 次除法释放约 9N 个除法器占用周期，重叠部分未必转化为总收益 |
| Matrix / MatrixMov / MatrixOP | 16 | 16 | 4×4 i32 行前缀仍需传播行间进位 |
| MemRead / MemWrite | 1 | 1 | 只含访存单元流水段，实际返回还需总线和 DRAM |

单 DRAM 接口，2 ranks，每 rank 8 颗 8 位器件，BL8。tCK 1250、tBURST 5000、tCL / tRCD / tRP 各 13750 ticks。峰值模型为 12.8 B/周期。增加 K 字节取指对应 K/12.8 个峰值带宽等效周期。重叠、行命中和分支改变实际时间，不宜把各项直接相加。

scope: gem5_minor_only

mapping_small 历史替换除法的案例释放了 37×9 = 333 个除法器周期，却增加 242 条 IntAlu 和 6400 B 取指，相当于 500 个峰值总线传输周期。最终多用 6392 周期。先估算数量级，再用 diff_runs 实测。以 guest instructions 和 numInsts 表示退休指令，committedInstType::total 另列为 op_class_total。AME 仅汇总三个 Matrix 类，搬运仍归入 MemRead / MemWrite。
