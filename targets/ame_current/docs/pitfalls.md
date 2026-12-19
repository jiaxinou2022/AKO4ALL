# 先看四个风险

1. [scope: compiler_lowering] 共享标量类型，拆开各目的状态。只读 B 可复用，改动后检查整寄存器栈存取。
2. [scope: gem5_minor_only] 无 L1/L2，mapping_small 的 36780 B 流量中取指占 32576 B。比较直接父版的取指、数据读写与分支误预测。
3. [scope: gem5_minor_only] 先核对行宽及循环轮数。63 B 行的 64 B 复制路径不执行，静态审计仍覆盖整个内核。
4. [scope: compiler_lowering] 展开步长、主段终点与余数起点共用同一因子，地址偏移注明元素或字节。

保留 -1、padding、字节尾、浮点位模式、warp 分块逆序以及 SF 行列步长。不得混用旧 SF driver。峰值与最低搬运量均为估算，缺失计数保持未知。静态重载包括函数尾声恢复，需按热点 PC 核实。

## 事件卡片索引

- scope: compiler_lowering — card_xame_hoist_split、card_xame_shared_dest、card_xame_loop_chain、card_unroll_single_factor
- scope: gem5_minor_only — card_nocache_fetch_amp、card_aligned_read_vs_zerofill、card_static_audit_zero_trip

## 旧布局对照

scope: gem5_minor_only

旧布局 expand_tail 每行 63 B，逐字节循环展开 2×、4× 后分别为 46,735 和 34,191 周期，加入对齐宽访存和 4/2/1 尾处理后为 24,366 周期。旧布局 mapping_small 路由循环展开 2× 后从 29,323 增至 33,612 周期。比较当前布局的实测值再决定是否展开。
