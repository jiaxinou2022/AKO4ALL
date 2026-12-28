# 硬件文档检索摸底

固定 ra_cmodel、kind=hardware 和 15 条查询。比较同一索引关闭与启用查询别名时的前三名。每条查询预设一个目标实体，命中按实体 ID 判定。少于三项时列出实际匹配，纯模糊建议不算命中。

| 组别 | 原始 BM25 | 加入别名 |
|---|---:|---:|
| 精确指令和寄存器 | 5/5 | 5/5 |
| 中英文口语 | 5/5 | 5/5 |
| 概念改写 | 2/5 | 5/5 |

| 查询 | 目标 | 原始前三名 | 命中 | 加入别名后的前三名 | 命中 |
|---|---|---|---|---|---|
| msettilek | bdl_ztt_tiles | bdl_ztt_tiles | 是 | bdl_ztt_tiles | 是 |
| mls.st | bdl_ztt_load | bdl_ztt_load | 是 | bdl_ztt_load | 是 |
| mmulacc.2d | bdl_ztt_mma | bdl_ztt_mma | 是 | bdl_ztt_mma | 是 |
| vle32.v | bdl_rvv_io | bdl_rvv_io | 是 | bdl_rvv_io | 是 |
| Acc0 寄存器容量 | bdl_ztt_regs | bdl_ztt_regs, bdl_rvv_width, bdl_tcm | 是 | bdl_ztt_regs, bdl_rvv_width, bdl_tcm | 是 |
| 矩阵和向量混用代价 | bdl_mix | bdl_mix, bdl_spm_route, bdl_rvv_width | 是 | bdl_mix, bdl_spm_route, bdl_rvv_width | 是 |
| 片上缓存怎么对齐 | bdl_ztt_load | bdl_ztt_load, bdl_spm_banks, bdl_cache | 是 | bdl_ztt_load, bdl_spm_banks, bdl_cache | 是 |
| DMA 发完能马上读结果吗 | bdl_dma | bdl_dma, bdl_mix, bdl_event_debug | 是 | bdl_dma, bdl_mix, bdl_event_debug | 是 |
| PPMU 怎么抓快照 | bdl_ppmu | bdl_ppmu | 是 | bdl_ppmu | 是 |
| 换了 RVV 后到底能上 e64 吗 | bdl_rvv_width | bdl_rvv_width, bdl_rvv_io | 是 | bdl_rvv_width, bdl_rvv_io | 是 |
| 左右两路都报到后再开工 | bdl_event | bdl_ztt_mma, bdl_scalar | 否 | bdl_event, bdl_event_debug, bdl_spm_epoch | 是 |
| 同一小块地方一边取一边放会打架吗 | bdl_spm_banks | bdl_event_debug, bdl_spm_banks, bdl_ztt_mma | 是 | bdl_event_debug, bdl_spm_banks, bdl_ztt_mma | 是 |
| 标称吞吐为什么跑不满 | bdl_ddr | bdl_spm_banks | 否 | bdl_ddr, bdl_ztt_store, bdl_ztt_tiles | 是 |
| 最后一轮只剩几行要怎么收尾 | bdl_ztt_tiles | bdl_rvv_io, bdl_ztt_store, bdl_ztt_load | 否 | bdl_ztt_tiles, bdl_ztt_store, bdl_ztt_mma | 是 |
| 上次失败的痕迹会影响下一次判断吗 | bdl_un | bdl_un, bdl_ztt_load, bdl_spm_route | 是 | bdl_un, bdl_ztt_load, bdl_spm_route | 是 |

## 漏召回与决策

- “报到”在规范中写作生产者到达。补充 event、到达计数和生产者，避免只匹配到左右操作数。
- “吞吐”未说明外存，原始查询只命中暂存区。补充有效带宽、利用率和 DDR。若要区分计算吞吐，仍需给出计算单元名称。
- “收尾”容易召回最后一次访存。补充尾块、有效尺寸和 msettilem，覆盖配置剩余行数的意图。

启用别名后，前两类合计命中率 100%，概念改写漏召回率 0%。保留 FTS5 与别名，不启用 Embedding RRF。

这是同一批查询上补词前后的诊断，不能当作独立泛化率。后续以新会话留出的查询复核 90% 命中和 30% 漏召回阈值。该结果也不能推断 GLM 重试次数或算子速度。

在仓库根目录运行 `python3 tools/doc_pipeline/eval_retrieval_probe.py` 可重建本表。详见[别名](../../../core/knowledge/aliases.yaml)与[冲突审计](routing_audit.json)。
