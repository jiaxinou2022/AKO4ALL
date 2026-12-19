# ame_current 指令速查

M 为 `!llvm.target<"riscv.ztt.matrix", i32, 4, 4>`，ACC 为 `!llvm.target<"riscv.ztt.acc", i32, 4, 4>`。gem5 提供 32 个 M 和 4 个 ACC，分组须按组宽对齐且不能越界。P 为 `!llvm.ptr`，X 为 i64。表中编号从 1 起，带 * 的行只在 ame_matmul 启用。延迟和发射间隔按 hardware_spec.yaml 的功能单元列出，访存另计总线与 DRAM 等待。

| MLIR Op | 汇编助记符 | 输入 → 输出 | 绑定目的 | 只读源 | 延迟/发射间隔 |
|---|---|---|---|---|---|
| ame.acquire | ame.acquire | X → X | 否 | 1 | 3/1 |
| ame.release | ame.release | 无 → 无 | 否 | 无 | 3/1 |
| ame.msettyp | msettyp | M,X → M | 是 1 | 2 | 16/16 |
| ame.asettyp * | asettyp | ACC,X → ACC | 是 1 | 2 | 16/16 |
| ame.mls.rm | mls.rm | M,P → M | 是 1 | 2 | 1/1 |
| ame.mss.rm | mss.rm | M,P → 无 | 否 | 1,2（写指向的内存） | 1/1 |
| ame.mzero.2d.m | mzero.2d.m | M → M | 是 1 | 无 | 16/16 |
| ame.mzero.2d.acc * | mzero.2d.acc | ACC → ACC | 是 1 | 无 | 16/16 |
| ame.mornot.ew | mornot.ew | M,M,M → M | 是 1 | 2,3 | 16/16 |
| ame.mprefixadd.row | mprefixadd.row | M,M → M | 是 1 | 2 | 16/16 |
| ame.mmulacc.2d * | mmulacc.2d | ACC,M,M → ACC | 是 1 | 2,3 | 16/16 |
| ame.mmov.m.a * | mmov.m.a | M,ACC → M | 是 1 | 2 | 16/16 |

取得所有权后用模板中获准的 csrw 清 amestatus，结束用 csrr 读回再释放。按元素类型设置描述符。mls.rm 和 mss.rm 按行主序搬运，存储要求 M，ACC 先用 mmov.m.a 转成 M。mmulacc.2d 在 ACC 上累加矩阵乘积。mornot.ew 将第二个输入与第三个输入的逐位反码做或。mprefixadd.row 分别计算各行含当前元素的前缀和，全局前缀需显式叠加之前各行的行和。搬运 i8 时用 `!llvm.target<"riscv.ztt.matrix", i8, 4, 4>`，一个 M 包含四块 4×4 i8，共 64 B。余数按逻辑行界单独处理。

## 状态管理

scope: compiler_lowering

1. 共享标量 %dtype，每个会被覆盖的目的状态独立配置。
2. 优先外提只读 B 的配置与加载。A、输出和 ACC 留在循环内，或沿每层 iter_args/yield 传递结果。
3. 物理 COPY 可能产生整寄存器栈存取。不要假定单条矩阵移动就能完成，检查分配后的汇编。
