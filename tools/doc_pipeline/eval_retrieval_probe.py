"""Frozen manual queries. Score first with literal BM25, then with reviewed aliases."""

from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.knowledge.index_store import HERE, search_knowledge
from core.target_loader import ROOT


PROBES = [
    ("msettilek", "ztt_tiles"),
    ("mls.st", "ztt_load"),
    ("mmulacc.2d", "ztt_mma"),
    ("vle32.v", "rvv_io"),
    ("Acc0 寄存器容量", "ztt_regs"),
    ("矩阵和向量混用代价", "mix"),
    ("片上缓存怎么对齐", "ztt_load"),
    ("DMA 发完能马上读结果吗", "dma"),
    ("PPMU 怎么抓快照", "ppmu"),
    ("换了 RVV 后到底能上 e64 吗", "rvv_width"),
    ("左右两路都报到后再开工", "event"),
    ("同一小块地方一边取一边放会打架吗", "spm_banks"),
    ("标称吞吐为什么跑不满", "ddr"),
    ("最后一轮只剩几行要怎么收尾", "ztt_tiles"),
    ("上次失败的痕迹会影响下一次判断吗", "un"),
]
GROUPS = ["精确指令和寄存器", "中英文口语", "概念改写"]


def probe():
    rows = []
    for i, (query, suffix) in enumerate(PROBES):
        target = "bdl_" + suffix
        row = [GROUPS[i // 5], query, target]
        for aliases in (None, HERE / "aliases.yaml"):
            result = search_knowledge(
                query, target="ra_cmodel", kind="hardware", aliases_path=aliases
            )
            ids = [c["id"] for c in result["matches"]]
            hit = target in ids and result["mode"] == "bm25"
            row.extend(
                [
                    ", ".join(ids)
                    + (" (建议)" if result["mode"] == "fallback" else ""),
                    hit,
                ]
            )
        rows.append(row)
    return rows


def report(rows):
    rates = [[sum(r[i] for r in rows if r[0] == g) for g in GROUPS] for i in (4, 6)]
    lines = [
        "# 硬件文档检索摸底",
        "",
        "固定 ra_cmodel、kind=hardware 和 15 条查询。比较同一索引关闭与启用查询别名时的前三名。每条查询预设一个目标实体，命中按实体 ID 判定。少于三项时列出实际匹配，纯模糊建议不算命中。",
        "",
        "| 组别 | 原始 BM25 | 加入别名 |",
        "|---|---:|---:|",
    ]
    for group, a, b in zip(GROUPS, *rates):
        lines.append(f"| {group} | {a}/5 | {b}/5 |")
    lines += [
        "",
        "| 查询 | 目标 | 原始前三名 | 命中 | 加入别名后的前三名 | 命中 |",
        "|---|---|---|---|---|---|",
    ]
    for group, q, target, before, hit, after, final in rows:
        lines.append(
            f"| {q} | {target} | {before} | {'是' if hit else '否'} | {after} | {'是' if final else '否'} |"
        )
    lines += [
        "",
        "## 漏召回与决策",
        "",
        "- “报到”在规范中写作生产者到达。补充 event、到达计数和生产者，避免只匹配到左右操作数。",
        "- “吞吐”未说明外存，原始查询只命中暂存区。补充有效带宽、利用率和 DDR。若要区分计算吞吐，仍需给出计算单元名称。",
        "- “收尾”容易召回最后一次访存。补充尾块、有效尺寸和 msettilem，覆盖配置剩余行数的意图。",
        "",
    ]
    first = sum(rates[1][:2]) / 10
    miss = (5 - rates[1][2]) / 5
    decision = (
        "进入本地 Embedding RRF 对照实验。"
        if miss > 0.3
        else "保留 FTS5 与别名，不启用 Embedding RRF。"
        if first >= 0.9
        else "优先检查指令和口语词条的覆盖率。"
    )
    lines += [
        f"启用别名后，前两类合计命中率 {first:.0%}，概念改写漏召回率 {miss:.0%}。{decision}",
        "",
        "这是同一批查询上补词前后的诊断，不能当作独立泛化率。后续以新会话留出的查询复核 90% 命中和 30% 漏召回阈值。该结果也不能推断 GLM 重试次数或算子速度。",
        "",
        "在仓库根目录运行 `python3 tools/doc_pipeline/eval_retrieval_probe.py` 可重建本表。详见[别名](../../../core/knowledge/aliases.yaml)与[冲突审计](routing_audit.json)。",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    output = ROOT / "evaluation/reports/knowledge/retrieval_probe_report.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report(probe()))
    print(output)
