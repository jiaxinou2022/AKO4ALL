# 同预算对照

A 调用旧工作区 AME wrapper 使用的 transplant/ame/benchmark.py 中的 run，一次只评选定 case。B 使用带 ROI 探针的 gem5 后端。两组共用不可变 driver、代码审计、Atomic 快筛和逐字节验证。两组从同一份 candidate MLIR 和 driver ABI 开始，每个 case 使用独立目录和新会话。固定客户端、GLM-5.4 版本、采样参数、输入、工具链和 Minor 配置。先各测一次相同基线，再按轮交替 AB、BA。不要将一组建议传给另一组。

- mapping_small 覆盖整数运算、直方图与前缀扫描。
- expand_tail 覆盖非对齐搬运与尾部。
- sf_row 覆盖搬运与 scale factor 双段编排。

这些是已有 MoE 操作的代表性路径。mapping 并非纯矩阵乘，不能据此推断高算力 GEMM 表现。

`python3 evaluation/ab_runner.py --a ./legacy-turn --b ./service-turn --out runs/ab01 --rounds 3 --timeout 300 --dry-run` 可预览调度。实际执行时提供两个本地单轮命令，去掉 dry-run。每次命令从 AKO_TASK、AKO_WORKLOAD、AKO_GROUP、AKO_MODEL、AKO_ROUND、AKO_TIMEOUT 取参数，在各自目录恢复先前进度，执行一次假设、编辑和评测，输出日志。命令负责真实选择模型，环境变量仅记录标签。每个 slot 包括模型与评测时间，失败和超时均耗用一轮。保留 budget.jsonl 和每轮输出。

同一组只按完整字节验证后的最佳 ROI 计分，另外报告失败、开销和独立留出输入验收。按 case 给出 baseline/best、加速比与 B/A，分开报告 wall time。禁止将 CLI 人工试跑计作模型 A/B。

## Windows 桌面实跑记录

2026-12-14 在 Windows Qoder CN 选择 GLM-5.4 高，两个独立会话分别收到相同带行号的原始 MLIR、固定形状、基线和三轮预算。工作区内使用只读文件工具获取源码。模型给出结构化差量，由本地评测器应用，未人工修正模型提交的 MLIR。第一轮按 A、B 发起，后续按回答就绪时间反馈，有交叠。桌面使用相同的每轮 300 秒观察上限，未通过无头程序强制计时。pair.json 中 eval_seconds 只涵盖评测，不比较模型响应时间。未测其余两个 case 的模型对照。

B 第一轮主动请求 get_hotspot_pcs，返回当前基线 ROI 的 8 个热点。diff_runs 为脚本自动调用。A 组只看到旧接口提供的正确性、编译错误、周期和指令数。A 与 B 第二轮均触发末尾语法错误，反馈中附有相同的括号配平提示。两组都在第 3 轮修复。失败保留，候选排序包含原始基线。两组最快候选和各自基线使用 seed 97 留出输入复验。最终结果见 [对照报告](reports/glm54/pair.md) 和 [B 组完整查询及摘要](reports/glm54/B.json)。独立的早期 CLI 试跑未参与本实验。

## 桌面适配和复测

在仓库根目录设置 AKO_CLIENT、AKO_MODEL 记录实际来源。给每组指定不同任务名，先运行第 0 轮。后续提交文件包含 parent（通过验证的父轮次）、hypothesis、edits。每处编辑是原始文件的起始行号、结束行号和完整替换文本组成的数组，从 1 开始且两端均包含。编辑不可覆盖祖先已修改区间。基于原版重写时用 parent=0。文件名由 workload 决定，模型不提供路径或可执行命令。

```bash
export AKO_CLIENT=qoder-cn AKO_MODEL=glm-5.4
python3 -m evaluation.desktop_turn --task experiment-B --case mapping_small --group B --round 0
python3 -m evaluation.desktop_turn --task experiment-B --case mapping_small --group B --round 1 --proposal B1.json
# 配对后按实际任务名分析
python3 -m evaluation.compare_pair --a glm54-mapping-A --b glm54-mapping-B --out runs/paired-report --accept-best
# 从已发布的 6 份候选直接复测，不需要桌面或模型账号。输出目录须是新目录。
python3 evaluation/ab_runner.py --replay evaluation/reports/glm54/pair.json --out runs/replay-01
```

对照报告逐项核对源码、输入和输出哈希、目标配置、工作负载、基线周期、模型与轮次。回放只重建候选和测量，校验每轮状态、失败阶段及周期。原始对话的主动查询只计入当次实跑。A/B 单组报告中的 compile_rate 包含基线，配对报告中的候选通过率排除基线。假设命中率只统计能匹配计数器且实际跑通的标签，和显式父轮次比较。未识别的自由文本标签不计入分母。
