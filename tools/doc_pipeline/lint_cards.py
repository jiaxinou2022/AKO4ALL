"""Validate generated knowledge, including offline archives, before indexing."""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import yaml

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.knowledge.schema import Card, count_tokens
from core.target_loader import ROOT, load_target

REPORT = ROOT / "evaluation/reports/knowledge/lint_report.json"
DIALECTS = {"scf", "arith", "llvm", "func", "memref", "builtin"}
DIRECTORIES = {
    "ame_current": "gem5_minor",
    "ra_cmodel": "cmodel",
    "archive_unimplemented": "unimplemented_archive",
}


def _policy(target):
    folder = ROOT / "targets" / target
    return _read_policy(
        target,
        *(
            (folder / name).stat().st_mtime_ns
            for name in ("isa_manifest.yaml", "hardware_spec.yaml")
        ),
    )


@lru_cache(maxsize=4)
def _read_policy(target, isa_revision, hardware_revision):
    pack = load_target(target)
    manifest = pack["isa_manifest"]
    allow = list(manifest["allow"])
    for rules in manifest.get("workload_allow", {}).values():
        allow.extend(rules)
    return (
        {ext.lower() for ext in manifest["extensions"]},
        re.compile("|".join(allow)),
        re.compile("|".join(manifest["deny"])),
        pack["hardware_spec"],
    )


def _conflicts(text, hw):
    """Compare affirmative claims against the active YAML, preserving explicit negation."""
    verified = hw["microarch_constraints"]["verified_from_config"]
    cache = (
        r"(?:l[12](?:[id])?(?:\s*/\s*l[12])?(?:\s*cache)?|[一二]级缓存|cache|高速缓存)"
    )
    positive = re.sub(
        r"(?:no |without |无|没有|不存在|未启用)\s*"
        + cache
        + r"|"
        + cache
        + r"\s*(?:is disabled|is absent|不存在|未启用|为零|[:=]\s*0\b)",
        "",
        text,
        flags=re.I | re.ASCII,
    )
    for level in ("l1", "l2"):
        if not verified[f"has_{level}_cache"] and re.search(
            rf"\b{level}(?:[id])?\b|{'一级' if level == 'l1' else '二级'}缓存",
            positive,
            re.I | re.ASCII,
        ):
            yield f"{level} unavailable in gem5_minor"
    if not any(verified[f"has_l{i}_cache"] for i in (1, 2)) and re.search(
        r"\b(?:[id]?cache|caches)\b|高速缓存", positive, re.I | re.ASCII
    ):
        yield "cache unavailable in gem5_minor"
    values = {k: v for k, v in verified.items() if type(v) in (int, float)}
    values["clock_hz"] = hw["clock_hz"]
    for key, value in re.findall(r"(\w+)\s*[:=]\s*(\d+(?:\.\d+)?)", text, re.ASCII):
        if key in values and float(value) != values[key]:
            yield f"{key} conflicts with hardware_spec ({values[key]})"
    units = {
        "int div": "int_div",
        "整数除法": "int_div",
        "matrix": "matrix",
        "矩阵": "matrix",
    }
    for unit, value in re.findall(
        r"(int div|整数除法|matrix|矩阵)\s*(?:latency|延迟)\s*(?:[:=为]|is)?\s*(\d+)\s*(?:cycles?|周期)",
        text,
        re.I | re.ASCII,
    ):
        key = units[unit.lower()] + "_op_lat"
        if int(value) != verified[key]:
            yield f"{key} conflicts with hardware_spec ({verified[key]})"
    dram = hw["memory_hierarchy"]["DRAM"]
    for value in re.findall(
        r"\bdram(?: bandwidth|带宽)?\s*(?:[:=为]|is)?\s*(\d+(?:\.\d+)?)\s*(?:B/cycle|字节/周期)",
        text,
        re.I | re.ASCII,
    ):
        if float(value) != dram["peak_bytes_per_cycle"]:
            yield "DRAM bandwidth conflicts with hardware_spec"
    for value, unit in re.findall(
        r"(\d+(?:\.\d+)?)\s*(GHz|MHz)\b", text, re.I | re.ASCII
    ):
        if float(value) * (1e9 if unit.lower() == "ghz" else 1e6) != hw["clock_hz"]:
            yield "clock conflicts with hardware_spec"


def isolation_errors(card: Card) -> list[str]:
    """Shared fail-closed gate for every common or gem5 card, including hand-written data."""
    if card.target not in ("common", "gem5_minor"):
        return []
    common = card.target == "common"
    exts, allow, deny, hw = _policy("ame_current")
    if common:
        cm_exts, cm_allow, cm_deny, _ = _policy("ra_cmodel")
    text = unicodedata.normalize("NFKC", card.search_text)
    errors = list(_conflicts(text, hw))
    if common and card.kind == "hardware" and card.scope != "isa_semantics":
        errors.append("only shared ISA semantics may be common hardware")
    if common and re.search(
        r"\b(?:riscv\.ztt|xame-gem5|ztt-0\.6)\b", text, re.I | re.ASCII
    ):
        errors.append("gem5 matrix ISA semantics cannot be shared")
    if re.search(
        r"(?<![a-z0-9])(?:rvv|dma|spm|tcm|zve\w*|vset\w*|vector|xtame|boscame|rv64\w*v\w*)(?![a-z0-9])"
        r"|\b(?:gpu|xthead|riscv\.v|nvgpu|riscv_vector|xame|rvm|(?<!riscv\.)ztt|amx)\."
        r"|暂存器存储|直接存储器访问|向量扩展|向量指令|Ztt[- ]?v?0\.[7-9]|scratchpad",
        text,
        re.I | re.ASCII,
    ):
        errors.append("unavailable hardware or dialect")
    for ext in card.isa_exts:
        name = ext.lower()
        if not (name in exts or name == "rv64im" and "rv64imafdc" in exts) or (
            common and name not in cm_exts
        ):
            errors.append(f"unsupported extension {ext}")
    dialects = DIALECTS if common else DIALECTS | {"ame"}
    for dialect in card.dialects:
        if dialect not in dialects:
            errors.append(f"unsupported dialect {dialect}")
    # Match complete mnemonics only. MLIR variables like %v and prose such
    # as "verify" are not assembly despite the manifest's broad v.* deny.
    words = re.findall(r"(?<![\w%@!])([a-z]\w*(?:\.\w+)*)", text.lower(), re.ASCII)
    candidates = set(card.ops)
    candidates.update(card.details.get("mnemonics", "").split())
    for word in words:
        if re.match(
            r"(?:ame\.|v\w+\.|m\w*\.|[am](?:get|set)typ|msettile|msetgroupmode|mlsparse"
            r"|csr[rw]|vset|rdcycle|rdinstret|rdtime|rdhpmcounter|fence|[ms]ret$)",
            word,
        ):
            candidates.add(word)
        elif deny.fullmatch(word) and not word.startswith(("v", "rd")):
            candidates.add(word)
    for op in sorted(candidates):
        dialect, dot, mnemonic = op.partition(".")
        if (
            dot
            and dialect in DIALECTS
            and not re.match(r"llvm\.(?:intr\.|inline_asm|fence|trap|inttoptr)", op)
        ):
            continue
        asm = (
            mnemonic
            if dialect == "ame" and mnemonic not in ("acquire", "release")
            else op
        )
        if (
            deny.fullmatch(asm)
            or not allow.fullmatch(asm)
            or common
            and (cm_deny.fullmatch(asm) or not cm_allow.fullmatch(asm))
        ):
            errors.append(f"unsupported instruction {op}")
    return errors


def _cells(line):
    return [s.strip() for s in re.split(r"(?<!\\)\|", line.strip("|"))]


def structure_errors(text, *, prose=True):
    """Check Markdown block boundaries without treating code as prose or tables."""
    fence = None
    rows = []
    last = ""
    for number, raw in enumerate([*text.splitlines(), ""], 1):
        line = raw.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), line):
                fence = None
            continue
        opening = re.match(r"(^`{3,}|^~{3,})", line)
        table = line.startswith("|") or (len(_cells(line)) > 1 and not opening)
        if rows and not table:
            if len(rows) < 3 or not all(
                re.fullmatch(":?-+:?", cell) for cell in rows[1]
            ):
                yield f"missing table header separator or data near line {number}"
            rows.clear()
        if not line or table or opening or line.startswith("#"):
            if (
                prose
                and last
                and not re.search(r"""[.?!。！？：:]["'”’」』）)*]*$""", last)
            ):
                yield f"possibly truncated paragraph before line {number}"
            last = ""
        else:
            last = line
        if opening:
            fence = opening[0]
        elif table:
            cells = _cells(line)
            if rows and len(rows[0]) != len(cells):
                yield f"inconsistent table columns at line {number}"
            rows.append(cells)
    if fence:
        yield "unclosed Markdown fence"


def _shingles(body):
    words = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]", body.lower())
    return set(zip(words, words[1:], words[2:]))


def _read(path):
    if path.suffix == ".jsonl":
        for line in path.read_text().splitlines():
            if line.strip():
                yield json.loads(line)
    else:
        data = (json.loads if path.suffix == ".json" else yaml.safe_load)(
            path.read_text()
        )
        yield from data if isinstance(data, list) else [data]


def _source_error(ref, pages):
    if not re.search(r"[^/]+\.\w+(?:#|:|\s+>|\s+p)\S", ref):
        return "missing source anchor"
    if pages is not None and ".pdf" in ref.lower():
        path, _, location = ref.partition("#p")
        for span in location.split(","):
            match = re.fullmatch(r"(\d+)(?:-(\d+))?", span)
            if not match or not 1 <= int(match[1]) <= int(
                match[2] or match[1]
            ) <= pages.get(path, 0):
                return "source out of inventory range"


def lint(targets=ROOT / "targets", *, pages=None):
    """Return a deterministic report, independent of the search index and raw manual."""
    errors = []
    cards = {}
    files = sorted(
        p
        for pattern in ("*/cards_generated", "archive_unimplemented")
        for folder in targets.glob(pattern)
        for p in folder.rglob("*")
        if p.suffix in (".json", ".jsonl", ".yaml", ".yml") and p.is_file()
    )
    for path in files:
        relative = path.relative_to(targets)
        folder = relative.parts[0]
        try:
            for n, item in enumerate(_read(path), 1):
                try:
                    card = Card.from_dict(item)
                except (TypeError, ValueError) as exc:
                    errors.append(f"{relative}:{n} schema: {exc}")
                    continue
                if card.target != DIRECTORIES.get(folder, folder):
                    errors.append(f"{card.id} target conflicts with {folder}")
                if card.id in cards:
                    errors.append(f"{card.id} duplicate id")
                    continue
                cards[card.id] = card
        except (OSError, ValueError, yaml.YAMLError) as exc:
            errors.append(f"{relative}: {exc}")
    if not cards:
        errors.append("no valid generated cards")
    sizes = []
    shingles = {}
    for key, card in cards.items():
        if reason := _source_error(card.source_ref, pages):
            errors.append(f"{key} {reason}")
        if card.parent_id:
            parent = cards.get(card.parent_id)
            if not parent or parent.parent_id or parent.target != card.target:
                errors.append(f"{key} missing, nested or cross-target parent")
        for reason in (
            *isolation_errors(card),
            *structure_errors(card.body),
            *structure_errors(card.wrong_right_snippet, prose=False),
        ):
            errors.append(f"{key} {reason}")
        if not card.search_text.strip() or re.search(
            r"[\x00-\x1f\x7f\ufffd]|<script\b", card.search_text, re.I
        ):
            errors.append(f"{key} unclean search_text")
        tokens = count_tokens(card.body)
        sizes.append(tokens)
        if tokens > 500:
            errors.append(f"{key} body exceeds 500 tokens ({tokens})")
        shingles[key] = _shingles(card.body)
    typical = sum(100 <= n <= 400 for n in sizes)
    if typical < len(sizes) * 0.95:
        errors.append("fewer than 95% of bodies have 100-400 tokens")
    for left, right in combinations(shingles, 2):
        a, b = shingles[left], shingles[right]
        if a and b and len(a & b) / len(a | b) > 0.85:
            errors.append(f"merge near-duplicates {left} and {right}")
    return {
        "files": len(files),
        "total": len(cards),
        "targets": dict(Counter(c.target for c in cards.values())),
        "scopes": dict(Counter(c.scope for c in cards.values())),
        "verified_by": dict(Counter(c.verified_by for c in cards.values())),
        "page_bounds_checked": pages is not None,
        "active_ids": sum(c.target != "unimplemented_archive" for c in cards.values()),
        "body_tokens": {
            "min": min(sizes, default=0),
            "max": max(sizes, default=0),
            "in_100_400": typical,
        },
        "errors": errors,
        "passed": not errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, default=ROOT / "targets")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()
    inventory = REPORT.with_name("export_knowledge_inventory.json")
    pages = None
    if args.targets == ROOT / "targets" and inventory.exists():
        rows = json.loads(inventory.read_text())["files"]
        pages = {row["path"]: row.get("pages") or 0 for row in rows}
    report = lint(args.targets, pages=pages)
    data = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(data)
    print(data, end="")
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
