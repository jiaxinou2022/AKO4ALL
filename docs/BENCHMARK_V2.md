# AKO-Sim 通用测试与验收

本实现对应 AKO4ALL-benchmark-v2.md 的 v1.1 约定。工作簿里的来源与覆盖等级只用于选型。实际输入来源见每个运行目录的 suite.json。首轮结果见[验证记录](../evaluation/reports/benchmark_v2/README.md)。

## 从一个新任务开始

在 AKO4ALL 根目录使用安装了 requirements.txt 的 Python。工具链位置见[迁移说明](MIGRATION_GUIDE.md)。首次使用应保证评测进程有独立的可写状态目录。

```bash
task=demo-rms-01
src=evaluation/workloads/rmsnorm
python3 -m interfaces.cli target-info --task "$task"
python3 -m interfaces.cli precheck --task "$task" --src "$src"
python3 -m interfaces.cli eval --task "$task" --src "$src" --workload rmsnorm --hypothesis baseline
python3 -m evaluation.trace_analyzer --task "$task" --accept-best
python3 -m interfaces.cli runs --task "$task"
python3 -m interfaces.cli restore --task "$task" --run accepted_best --dest "runs/$task/work"
```

MoE 用 mapping_small 或 expand_tail 作 workload，原始源码目录为 ../ame-optimized-kernels/kernels/moe。每个 workload 新建任务，在同一任务中依次评测原始源码和 candidates/accepted。sf_row 使用两段 ROI，现已通过完整清单验收。其保护检查的 Atomic 日志上限为 40 亿 tick，仍要求捕获全部四次标记写入。每项任务以首次成功计时为基线。请先跑基线再跑候选。

## 三个阶段

1. 搜索。get_target_info 的 contracts 字段展示维度、布局、保护规则、不变量与边界轴。评测冻结清单，源码预检和审计后，默认用 Atomic 跑两组快筛和固定回归，包含 mapping 的 17、33 专家输入。原 ELF 在 Minor 计时并检查输出。若相对最快合格搜索记录的加速比严格大于 1.03，再跑优先队列前两例。best 是 trial_best 的兼容别名。list_runs 的 trial_eligible 和 validation 分别给出搜索资格与正式验收状态。
2. 采用。--accept-best 与 --check-boundaries 执行相同的完整验证。先验基线，随后按周期升序逐一验证，首个错误立即停下当前候选。没有合格结果则报错。未带参数的分析仅输出 trial_best。正式恢复使用 accepted_best。旧任务缺少冻结证据时须重建新任务，旧报告仅供历史参考。
3. 发布。指定同一候选的各任务运行编号，首次发布重新执行边界、回归、独立发布输入、原 ELF 计时和独立保护构建。相同证据再次发布时复核签名并复用结果。若要重新执行，使用新任务。按数据来源分别报告等权几何平均加速比，默认任何一项周期超过其基线 102% 时返回失败。--max-regression 可改该上限。联合构建的每个 workload 都要列出。

```bash
python3 -m evaluation.benchmark.publish task-map/RUN_ID_MAP task-expand/RUN_ID_EXPAND --out runs/moe-release.json
```

## 接入算子

- 同 ABI 新 workload 复制 evaluation/workloads 下最接近的目录，更新 workload_spec.json 和 suite.yaml。source_ref 使用 source、path、symbol 定位。每个目录名是本地 workload ID。base 的维度必须和 shapes 一致。priority_order 必须是边界轴取值的完整排列。分布与取值交叉，非法形状记录到 excluded。历史输入使用预先核对的字节摘要锁定。
- 新 ABI 参考 rmsnorm。提供候选 MLIR、可信驱动、宿主参考与比较器，更新 suite.REGISTRY、gem5 编解码和构建、workload_target 与静态分析的符号表。通用分析器和排名逻辑不需要增加算子分支。当前实现只执行已注册的连续、无别名、非原地 ABI。原地写和原子归约配置拒绝接入，需先实现对应范围与误差检查。
- 实际样本仅支持 mapping 的离线专家 ID 接口。把已经解码的 JSON 放在 evaluation/samples/<sample_id>.json，提供 version、tokens、experts、topk 和二维 expert_ids。input 填 sample_id、version、conversion_version、sha256 及 origin。metadata_driven_synthetic 只使用匹配的元数据。real_trace_raw 要求原样行数匹配。real_trace_sliced 要求 slice_policy 包含 method=token_indices、唯一行号 indices、直方图总变差阈值 max_tv，并保持专家集合。新建独立 workload，原性能输入不变。适配器不下载数据，不自动判断上游样本真实性。
- 正式凭据默认存放于 ~/.local/state/ako-sim，可由评测进程预设 AKO_EVIDENCE_DIR。密钥派生独立留出与发布输入，私有输入在临时目录运行。不要把密钥、凭据或私有数据交给优化进程。凭据与运行目录绝对路径绑定，迁移或丢失后需重新评测。独立目录与签名可检测运行目录内的篡改。若 Agent 有同一系统账号的任意 shell 权限，应将评测服务放在独立账号下运行。同账号本地运行没有操作系统级隔离。
- 保护版 ELF 复用原 kernel 对象，另编受信任驱动。对固定输入、回归和最高优先级边界检查前后保护字、只读副本、不同输出填充值，并按 gem5 MemoryAccess 日志检查标记内的 CPU 数据访问。栈只检查总范围，未证明栈内各临时对象或所有内部 AME 访问的安全性。日志超出窗口、缺失或不完整时不得发布。未覆盖的输入不作内存安全承诺。

## 优化器 v2

新增 [ame_matmul](../evaluation/workloads/ame_matmul/) 使用共享 B 的多组 4×4 有符号 i32 乘法。基于 Buddy 的 AME 示例改为指针 ABI 和动态批量，独立 Python 参考按普通整数计算。用上面的 RMSNorm 流程，把 workload 改成 ame_matmul，src 改成 evaluation/workloads/ame_matmul/matmul.mlir 即可。参考 [周期计数器口径](minor_counters.md) 和 [基线记录](baseline_inventory.md)。更换构建和目标配置后，另建任务保留旧凭据。

基线的 workload_profile 展示公开 perf 形状，其他样本的输入不进入提示。每次后续成功评测自动给出 vs_parent 和 vs_best。decision_hint 只用于搜索，继续使用独立验收和发布检查。用 --public-trace 同步导出精简工具日志。跨 ABI 发布时用 --bundle 指向一个目录，放入全部参与评测的 .mlir 文件。脚本核对每份已验证的编译输入以及目录文件的完整覆盖，同名文件必须逐字节相同。单一 ABI 的旧命令保持可用。

```sh
python3 -m evaluation.trace_analyzer --task TASK --accept-best --public-trace
python3 -m evaluation.benchmark.publish EXPAND_TASK/EXPAND_RUN MAT_TASK/MAT_RUN --bundle BUNDLE_DIR --out runs/release.json
```
