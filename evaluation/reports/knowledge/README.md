# CModel 知识检索与编译诊断验收

本轮将语法修复的依据放在本机编译结果上。硬件手册负责解释机制，执行权限取自目标清单。GLM 可以通过 MCP 的 `search_knowledge` 主动查找，也可以直接读取 `precheck_kernel` 的类型诊断和代码示例。

## 验收摘要

全量回归通过 89 项，其中原有 63 项、新增 26 项。Windows 到 WSL 的 MCP 自检发现 7 个工具，实际预检通过。全量重建前后的语法库、三份分流卡片、输入清单、冲突审计与验证结果哈希一致。

| 项目 | 实测 | 证据 |
|---|---|---|
| 操作声明 | 从 LLVM 与 Buddy TableGen 导出 188 项，149 项有短示例，全部 12 个允许的 AME 操作有示例 | [语法库](../../../core/knowledge/op_registry.json) |
| 独立复核 | 268 个片段均通过本机 buddy-opt，单例最多 8 行。另 39 个操作仅保留声明和约束 | [编译复核](compiler_check.json) |
| 历史错误 | 三个任务共 9 条全部命中。3 条 while、1 条 for、2 条 cmpi 走模板，3 条类型冲突命中 index → i64 | [复核脚本](../../../tools/check_knowledge.py) |
| 未见错误 | 7 个操作语法错、5 个类型错，验证所有返回示例可被本机编译器接受 | [泛化测试](../../../tests/test_knowledge_generalization.py) |
| 手册覆盖 | 43 个文件明确去向。新版手册 167 页，3,997 个内容块含 318 张表格，其中 40 张跨页拼接 | [输入清单](export_knowledge_inventory.json) |
| 自动分流 | 53 个汇编签名按指令族归并。共 41 张手册卡片，其中 CModel 21 张、公共 1 张、归档 19 张 | [章节和实体审计](routing_audit.json) |
| 上线检查 | 41 张卡片结构、长度、来源、重复度和隔离检查通过，正文估算 115–193 tokens | [质量报告](lint_report.json) |
| 检索 | 149 个操作模板、11 张 RA 卡、7 张 gem5 卡、22 张手册卡合计 189 条。15 个查询原始命中 12 条，补充别名后 15 条 | [逐查询前三名](retrieval_probe_report.md) |

前三名评测只查询 CModel 可见的硬件卡。补词使用了原来的三个漏项，结果说明已覆盖这批表达。下次用独立查询验证泛化。当前保留本地 SQLite FTS5 和重排接口。此次没有启动新模型会话，无法据此估计实际语法重试率下降幅度。

## 用法

在 AKO4ALL 根目录运行以下命令。MCP 和 CLI 共用同一服务。首次查询自动建立本地索引。更改、删除或增加卡片文件只会更新相应来源的记录。目标清单或校验逻辑变更后重新审核全部来源。

```bash
export AKO_RA_PROFILE=soc4
python3 -m interfaces.cli target-info --target ra_cmodel --workload ame_matmul --src targets/ra_cmodel/soc/matmul.mlir
python3 -m interfaces.cli search-knowledge --target ra_cmodel --kind syntax --query scf_whil
python3 -m interfaces.cli search-knowledge --target ra_cmodel --kind hardware --scope memory_hierarchy --query bank
python3 -m interfaces.cli search-knowledge --target ame_current --dialect ame --query ame_mulac --top-k 3
```

- 初次查询目标时按算子或显式源码扫描方言。默认规则、经验和陷阱的注入预算为 600 个估算 token，硬件契约与主动查询另计。兼容旧的 doc_topic 和 query 参数。
- 查询时指定 target_id。ame_current 对应 gem5_minor，ra_cmodel 对应 cmodel。检索和拼写建议只可看到本目标和 common。mode=fallback 表示相近主题。合法词条不足五个时不放宽过滤条件。返回的语法只经解析与类型验证，仍需检查候选的编译、指令白名单、功能与性能。
- 预检失败时先看 errors[0] 的行列和上下文。类型错误用 got_type、expected_type 与 conversions 判断需改签名还是转换，扩宽前区分有符号和无符号。解析错误优先返回模板，匹配人工规则时还有 WRONG/RIGHT 对照。缺少精确模板时查询语法索引。完整日志保留在本地。
- 手册信息均标记 doc_unverified。手册提到一个硬件模块不代表算子可以直接发出相关指令。归档内容不进入检索。尤其注意手册第 49–50 页的三个尺寸配置指令，funct7 写作 0x6b，本机受信叶函数使用 0x53。SPM、TCM 容量以及 SPM、PPMU 基址也有差异。沿用原清单与本机受信实现，见[逐项记录](routing_audit.json)。

## 离线重建

依赖仓库当前配置的 Python、SQLite FTS5、PyYAML、jsonschema 和本机编译器。语法库默认使用同级 buddy-mlir、llvm-project 及 toolchains，可传 --buddy 与 --llvm 调整源码根。手册规范化额外使用 PyMuPDF，本次版本为 2.3。使用已生成卡片无需安装 PDF 依赖。

```bash
python3 tools/build_op_registry.py --fresh
python3 tools/doc_pipeline/normalize_docs.py
python3 tools/doc_pipeline/chunk_to_cards.py
python3 tools/doc_pipeline/lint_cards.py
python3 -m core.knowledge.index_store --fresh
python3 tools/check_knowledge.py
python3 tools/doc_pipeline/eval_retrieval_probe.py
python3 -m pytest -q
```

若本机保留原始三个 glm54-soc 任务，可用 `python3 tools/check_knowledge.py --history --out evaluation/reports/knowledge/compiler_check.json` 同时复核旧轨迹。省略 --fresh 时，编译器二进制与源片段摘要均相同才复用语法验证结果。

手册处理采用针对当前版本复核过的章节、证据锚点和指令族规则。自动解析表格、签名和操作数，正文摘要由规则提供。新版手册要先核对版式、摘要和冲突，再更新版本摘要。中间 Markdown、原始表格、日志和 SQLite 数据库留在本机。token 数按汉字、英文词、数字与标点估算，未调用 GLM 分词器。
