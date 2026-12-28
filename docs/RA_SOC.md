# RA SoC 运行与计量

使用 `ra_cmodel/model` 的 KmhSoc StandardV1。SoC 模式让 SYSCTRL、控制核、矩阵后端、共享 SPM、PPMU 在同一个 `KmhSoc::step()` 中前进。保留[旧运行时](RA_CMODEL.md)用于复现。依赖路径、Buddy 和 LLVM 版本相同，两个宿主 runner 分开构建。

## 构建与调用

在 WSL Ubuntu 的 AKO4ALL 根目录运行。仅构建步骤需要能够找到 CMake 和 Ninja，保持后续 Python 环境不变。

```bash
PATH="$HOME/micromamba/envs/tilelang-riscv-x86/bin:$PATH" bash backends/cmodel/soc/build_runner.sh
export AKO_RA_PROFILE=soc4
task="native-$(date +%s)"
args=(--task "$task" --target ra_cmodel --workload ame_matmul)
src=targets/ra_cmodel/soc/matmul.mlir
python3 -m interfaces.cli target-info "${args[@]}"
python3 -m interfaces.cli target-info "${args[@]}" --topic experience
python3 -m interfaces.cli precheck "${args[@]}" --src "$src"
python3 -m interfaces.cli eval "${args[@]}" --src "$src" --backend cmodel --hypothesis baseline
python3 -m evaluation.trace_analyzer --task "$task" --accept-best
```

| AKO_RA_PROFILE | ame_matmul | expand_tail |
|---|---|---|
| runtime 或未设置 | 普通 i32 布局，原单核入口 | 原单核入口 |
| soc1、soc2、soc4 | 原生 Ztt，分别至多 1、2、4 个 hart | 单 hart 执行，采集 SoC 计数器 |

`AKO_CMODEL_ROOT` 指向发行包的 ra_cmodel。若设置 `AKO_SOC_BUILD`，构建和运行都用同一绝对目录。默认为 runs/cmodel-soc/build。每个任务固定一个 profile，验收与结果导出时也要保留相同环境。通过 scripts/setup_agent.py 配置 Windows Qoder 时会传递 AKO_RA_PROFILE。先确认目标查询返回 hardware_spec.soc_profile 和所需 mode。历史运行不随新 profile 自动转换。

## 矩阵数据与接口

- 原始输入、随机种子、i32 参考实现和套件保持不变。原始 i32 值域为 [−16,16]，打包器逐个检查，超出契约即拒绝。主机完成 A 的无损 i8 打包和 B 的转置打包，模型计算有符号 i8 × i8 → i32。报告的模型步数**不含主机打包、结果拆包和校验**。
- 依据手册第 41、45、53、56 页和发行包 model/test_kmh_ztt_data.cpp。Ztt v0.7 描述符启用整数 Sign 位。M1、M2 为输入，Acc0 为累加器，每次从共享只读零区加载初值。固定叶函数在 [ztt.S](../backends/cmodel/soc/ztt.S)，通过受信任的 0x2b 编码实现类型、M/K/N、加载、MMA、存储。MLIR 只能通过声明的 ako_ztt 调用该路径。逐 hart 核验动态操作数量，每次 MMA 对应 3 次加载、1 次存储。
- 对每个 hart，参数为首块 A、共享 B、首块输出、局部块数。每个 A 块占 128 字节，输出块占 512 字节。M 取 4、8、…、32，N 和 K 固定为 4。每行 A 为 32 字节，输出为 128 字节。128 是 A **块距**，用它作行距会让第 5 行跨到错误位置。测试单块时无法发现。
- SYSCTRL 为每个 hart 写入独立入口，每核 64 KiB 栈及 64 字节请求区。活动核数取块数与配置上限的最小值。核 h 处理 [floor(T·h/H), floor(T·(h+1)/H))，读取共享权重并写不相交的输出。以所有 hart 和 AII 空闲、每个返回槽成功为完成条件。一次共同启动和汇合，不涉及核间归约、事件屏障或跨芯片通信。
- 对照原始 i32 输出逐字节检查。检查输入、隔离区、零区和每行 112 字节未使用列，保护复验改变间隔和毒值。末态检查无法排除所有越界读和写后恢复。受信任文件摘要位于 targets/ra_cmodel/soc/trusted.json。更改构建代码需重新审核和固定摘要，另开任务。

## 计数器与复验

MCP 调用 `query_profile` 时传入 `{"action":"get_hart_counters","run_id":"<ID>"}`。评测与父版对比也携带 soc_counters。

| 来源 | 字段 | 解释 |
|---|---|---|
| SYSCTRL 启动至全部结束 | model_steps、halt_step | 全局步数与每核停止步。不可将各核时间相加当作耗时 |
| PPMU MMIO | ppmu_awake | 0x08020000 基址、64 位访问、page 0 槽 190–193。非休眠采样，含等待 |
| PPMU 试读 | ppmu_rvm_slot64、ppmu_spm_slot172 | StandardV1 未接通的事件返回 null，保留未知 |
| 控制核与卸载接口 | retired、ztt_load、ztt_mma、ztt_store、rvv | 退休指令和卸载请求计数。不同于 PPMU |
| 共享 SPM 传输模型 | requests、physical_reads、physical_writes | 传输模型记录的次数，不能据此推断字节或实际带宽 |
| PC 采样 | get_hotspot_pcs | 汇总非停机 hart 的步前 PC，采样之和可以大于墙钟步数，无法指认具体阻塞原因 |

同一 ELF 的核数对照使用已验收且发布复验通过的矩阵任务。在原 profile 下执行 `python3 -m evaluation.soc_replay 任务名/运行ID --out scaling.json`。工具重用原 ELF 和相同输入，改变分片核数，比较输出摘要和原核数下完整计数器。这些测量独立于优化器排名。

通过 `python3 -m evaluation.soc_history 任务名1 任务名2 --out history.json` 汇总父版、配置摘要、常见错误、每核活动和 Ztt/传输计数。发现旧配置时保留不可复验状态。将经验证的经验写回 [experience](../targets/ra_cmodel/docs/experience.md)。不要将模型自由文本直接作为后续会话指令。

## 计时前的跨块检查

复盘 429 步候选后，评测在普通功能检查与计时之间增加一例 8H+1 组矩阵。单核、双核、四核分别为 9、17、33 组，至少一个 hart 得到 9 组。这样可以在第二次迭代检查实际偏移。该用例在新评测的 next_block_check 中记录，不改变原有签名套件、原始计时形状或历史验收记录。

## 实测与复盘

[GLM-5.4 实验报告](../evaluation/reports/glm54_soc/README.md)包含同 ELF 核数对照、展开短行测试和失败案例。通过 get_target_info 查询 experience、scf_idioms 或 mlir_idioms，可读取[历史经验](../targets/ra_cmodel/docs/experience.md)和本机验证过的循环语法。

## Target Pack 经验检索

[语法库、硬件手册和检索的重建与验收](../evaluation/reports/knowledge/README.md)记录了七个 MCP 工具中的新增工具 search_knowledge。

RA 的经验来自 [cards.yaml](../targets/ra_cmodel/cards.yaml)，由人工复核的历史观测、失败反例和 Buddy 示例组成。工具只读取仓库内的卡片和文档，运行时不读取原始轨迹，不调用外部检索服务。模型仍需重新测量。经验更新不改变硬件配置哈希、计分或验收规则。

- 首次 get_target_info 指定 workload_id，retrieved_cards 返回当前算子与 profile 的前两条历史经验。显式请求 doc_topic=experience 可取最多三条。未指定算子时，该主题仍提供完整的分组笔记。
- 需要具体示例时，优先用 search_knowledge，显式传 target_id。可选 kind、scope、dialect 和 top_k。兼容旧的 get_target_info(query=...)，原有 retrieved_cards 保留当前算子和模式筛选，新增 knowledge 提供按目标隔离的全文检索结果。
- precheck_kernel 和 eval_kernel 的 MLIR 预检失败时，先解析首个诊断和对应代码，优先在 errors 中返回本机验证的语法模板或类型转换路径，再查询相关语法。手工对照示例放入 diagnostic.injected_cards。先对照类型、标点与操作数，再决定如何修改。
- 本地轨迹记录调用参数和返回的卡片 ID。公开轨迹保留 retrieved_card_ids、knowledge_ids 和诊断卡片，省略自由查询文本。新增经验时记录适用算子、配置、条件、反例及证据路径。语法示例需要通过本机 Buddy 验证。

```bash
export AKO_RA_PROFILE=soc4
python3 -m interfaces.cli target-info --target ra_cmodel --workload ame_matmul --query 步长
python3 -m interfaces.cli search-knowledge --target ra_cmodel --kind syntax --query scf.for
```

旧版 SoC 轨迹回放覆盖 9 条已知错误。scf.while 签名 3 条、arith.cmpi 逗号 2 条、scf.for 状态和归纳变量 4 条。样本同时用于制定匹配规则，只说明覆盖了这些案例。后续对照实验应使用独立会话、相同起点与计时预算，比较首次预检通过率、同类连续失败次数、恢复到通过所需调用数和最终验收结果。
