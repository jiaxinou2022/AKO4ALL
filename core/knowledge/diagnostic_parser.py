"""Resolve the first diagnostic before transport truncation, using the compiler's type order."""

from functools import lru_cache
from pathlib import Path
import re
import yaml

from core.knowledge.context import vector_op
from core.knowledge.index_store import active, registry, search_knowledge
from core.target_guidance import syntax_issue

TYPE_RULE = "这是操作数或循环变量类型不匹配，必须通过修正类型签名或插入类型转换指令解决，禁止通过重命名变量尝试修复。"
LOCATION = re.compile(r":(\d+):(\d+):\s*(?:fatal )?error:\s*(.*)")
OP = re.compile(r"(?<![!%@#\w.])([a-z]\w*\.[a-z][\w.]*)")


@lru_cache
def edges():
    return yaml.safe_load(Path(__file__).with_name("type_conversions.yaml").read_text())


def conversions(got, expected, target):
    matches = []
    for row in edges():
        if row.get("target", active(target)) != active(target):
            continue
        if re.fullmatch(row["from_type_pattern"], got) and re.fullmatch(
            row["to_type_pattern"], expected
        ):
            matches.append(
                dict(
                    op=row["conversion_op"],
                    example=row["one_line_example"].format(src=got, dst=expected),
                    **({"condition": row["condition"]} if "condition" in row else {}),
                )
            )
    return matches


def parse(stderr, source):
    if isinstance(stderr, bytes):
        stderr = stderr.decode(errors="replace")
    match = LOCATION.search(stderr)
    line, col = (int(match[1]), int(match[2])) if match else (0, 0)
    msg = match[3] if match else stderr.strip().split("\n")[0]
    lines = source.splitlines()
    text = lines[line - 1] if 0 < line <= len(lines) else ""
    op = re.search(r"'([\w.]+)' op\b|custom op '([\w.]+)'", msg)
    if op:
        name = op[1] or op[2]
    else:
        names = OP.findall(text.split("//")[0])
        name = next((n for n in names if n in registry()), names[0] if names else None)
    got = expected = None
    conflict = re.search(
        r"expects different type than prior uses: '([^']+)' vs '([^']+)'", msg
    )
    constraint = re.search(r"must be (.*?), but got '([^']+)'", msg)
    edge = re.search(
        r"operand type #\d+ '([^']+)' should match successor input type #\d+ '([^']+)'",
        msg,
    )
    if edge:
        got, expected = edge.groups()
    elif conflict:
        expected, got = conflict.groups()
    elif constraint:
        expected, got = constraint.groups()
        bank = re.match("AME (matrix|accumulator) target-extension type", expected)
        if bank and "riscv.ztt." in got:
            expected = re.sub(
                r"ztt\.(matrix|acc)\b",
                "ztt." + ("matrix" if bank[1] == "matrix" else "acc"),
                got,
            )
    else:
        other = re.search(
            r"expected (?:type )?'([^']+)'[, ]+(?:but )?(?:got|found|provided) '([^']+)'",
            msg,
        )
        if other:
            expected, got = other.groups()
    context = "\n".join(lines[max(0, line - 2) : line])
    tag = syntax_issue(context, msg)
    return dict(
        line=line,
        col=col,
        source_line=text,
        error_category="type_mismatch" if got else "syntax",
        op_name=name,
        got_type=got,
        expected_type=expected,
        raw_error=msg,
        issue=tag,
    )


def route(parsed, target):
    """Only validated templates can be sent as repairs. Fall back to scoped summaries."""
    target = active(target)
    name = parsed["op_name"]
    if parsed["issue"] == "induction_type":
        name = "scf.for"
    result = {}
    got, expected = parsed["got_type"], parsed["expected_type"]
    if got and expected:
        result.update(got_type=got, expected_type=expected, rule=TYPE_RULE)
        fixes = conversions(got, expected, target)
        if fixes:
            result["conversions"] = fixes
            return result
    entry = registry().get(name)
    if (
        entry
        and entry.minimal_examples
        and (entry.dialect != "ame" or target == "gem5_minor")
        and (not vector_op(name) or target == "cmodel")
    ):
        result["template"] = entry.minimal_examples[0]["code"]
        if not got:
            return result
    query = " ".join([name or "", parsed["raw_error"]]).strip()[:256]
    if query:
        search = search_knowledge(query, kind="syntax", target=target, top_k=2)
        result["related"] = [
            dict(
                id=c["id"],
                source_ref=c["source_ref"],
                reference=c.get("wrong_right_snippet") or c.get("body") or c["title"],
            )
            for c in search["matches"]
        ]
        if search["mode"] == "fallback":
            result["suggested_terms"] = search["suggested_terms"]
    return result


def feedback(parsed, target):
    """Keep full raw logs local. Emit just the pointed line and a short solution."""
    out = route(parsed, target)
    out["op_name"] = parsed["op_name"]
    line = parsed["source_line"]
    start = max(0, parsed["col"] - 80)
    out["source_line"] = line[start : start + 160]
    if start:
        out["start_column"] = start + 1
    return out
