# 矩阵指令
Buddy 使用 !llvm.target<"riscv.ztt.matrix", i32, 4, 4>。msettyp 建立描述符。mls.rm / mss.rm 读写行主序 tile。mprefixadd.row 仅做行内前缀和，需显式传播行间进位。i8 搬运把四个小方块打包到 64 B。复用已失活的矩阵状态可避免后端插入整寄存器栈拷贝。
