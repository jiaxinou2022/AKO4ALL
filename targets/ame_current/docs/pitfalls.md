# 验收
保留 -1 无效路由、padding、字节尾和原始浮点位模式。mapping 按 warp 分块逆序。SF 行主序和列主序步长不同。不要混用旧版 SF driver。Matrix 提交数不含归到 MemRead/Write 的搬运，不能当作忙周期。DRAM 带宽包括取指。有效工作量和峰值模型见 workload_spec.json 与 hardware_spec.yaml 的 TODO_CONFIRM，搬运按字节写入计，不代表浮点运算。
