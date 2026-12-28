"""Bounded retrieval from curated RA target files. No trace text enters the prompt."""

import re

import yaml

from core.target_loader import TARGETS, read_doc


def syntax_issue(line, message):
    if "arith.cmpi" in line and "expected ','" in message:
        return "cmpi_comma"
    if "scf.while" in line and ("type" in message or "->" in message):
        return "while_signature"
    if "iter_args" in line and "expected ',' or ')'" in message:
        return "iter_args_syntax"
    if "scf.for" in line and "expects different" in message:
        return "induction_type"
    if "alignment" in message and ("llvm.load" in line or "llvm.store" in line):
        return "alignment"


def retrieve(pack, workload, *, query=None, issue=None, history=False):
    """Default to two workload lessons. Diagnostic matches take priority over text."""
    if pack["target_id"] != "ra_cmodel":
        return []
    if query is not None and (
        not isinstance(query, str) or not query.strip() or len(query) > 160
    ):
        raise ValueError("query must contain 1..160 characters")
    from core.knowledge.context import TaskRetrievalContext

    context = TaskRetrievalContext.from_pack(pack, workload)
    mode = pack["hardware_spec"].get("soc_profile", {}).get("mode", "runtime")
    rows = yaml.safe_load((TARGETS / "ra_cmodel/cards.yaml").read_text())
    wanted = "for_state" if issue in ("iter_args_syntax", "induction_type") else issue
    words = set(re.findall(r"[a-z0-9_.]+", (query or "").lower()))
    ranked = []
    for row in rows:
        if "evidence" in row and not context.allows(row, query):
            continue
        if row.get("workload", workload) != workload:
            continue
        if mode not in row.get("profiles", [mode]):
            continue
        if wanted:
            score = int(row["id"] == wanted)
        elif query:
            score = sum(
                key in words or (not key.isascii() and key in query)
                for key in row["keys"] + row.get("workload_aliases", [])
            )
        else:
            score = int("evidence" in row)
        if score:
            ranked.append((score, row))
    ranked.sort(key=lambda pair: -pair[0])
    result = []
    limit = 3 if history and not query else 2
    for _, row in ranked[:limit]:
        card = {
            k: v
            for k, v in row.items()
            if k
            not in (
                "keys",
                "profiles",
                "workload",
                "block",
                "execution_modes",
                "required_units",
                "actionable_in_current_ir",
                "workload_aliases",
            )
        }
        if row.get("block"):
            doc = read_doc("ra_cmodel", row["topic"])
            card["example"] = doc.split("```mlir\n", 1)[1].split("```", 1)[0].strip()
        result.append(card)
    return result


def syntax_cards(pack, workload, verified):
    if not verified.get("errors"):
        return []
    error = verified["errors"][0]
    issue = error.get("syntax_issue")
    if "syntax_issue" not in error:  # Older bounded trace, before issue tagging.
        issue = syntax_issue(" ".join(error["snippet_3lines"]), error["message"])
    if not issue:
        return []
    if pack["target_id"] == "ra_cmodel":
        return [
            dict(id=c["id"], rule=c["rule"], example=c["contrast"])
            for c in retrieve(pack, workload, issue=issue)
        ]
    if issue == "alignment":
        return []
    from core.knowledge.index_store import search_knowledge

    name = "for_state" if issue in ("iter_args_syntax", "induction_type") else issue
    matches = search_knowledge(name, kind="syntax", target=pack["target_id"], top_k=1)[
        "matches"
    ]
    return [
        dict(id=c["id"], rule=c["body"], wrong_right_snippet=c["wrong_right_snippet"])
        for c in matches
        if c["id"] == name
    ]


def dialect_rules(pack, source_path, workload):
    """Read just the requested files, falling back to the local workload's kernel."""
    from pathlib import Path
    from core.target_loader import ROOT, dependencies

    tc = pack["toolchain"]
    if source_path:
        src = Path(source_path).resolve(strict=True)
        if src.is_file() and src.suffix != ".mlir":
            raise ValueError("expected MLIR input")
    elif not workload:
        return {}
    elif pack["target_id"] == "ame_current" and workload == "ame_matmul":
        src = ROOT / "candidates/accepted_v2"
    else:
        src = dependencies(pack) / tc["project"] / tc["source_dir"]
    files = [src / n for n in tc["source_files"]] if src.is_dir() else [src]
    used = set()
    for path in files:
        if not path.is_file():
            continue
        code = re.sub(r"//[^\n]*", "", path.read_text())
        used.update(
            re.findall(r"(?<![!%@#\w.])(scf|arith|func|llvm|memref|ame)\.\w+", code)
        )
    rules = {
        "scf": "Match induction, carried and yield types. Default IV is index.",
        "arith": "Match operand types. Compare to produce i1.",
        "func": "Preserve the entry signature and return types.",
        "llvm": "Use typed GEP indices and explicit byte alignment.",
        "memref": "Use index coordinates and preserve layout.",
    }
    if pack["target_id"] == "ame_current":
        rules["ame"] = "Split tied destinations. Audit register transfers."
    return {k: v for k, v in rules.items() if k in used}
