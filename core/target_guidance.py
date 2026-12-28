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
    mode = pack["hardware_spec"].get("soc_profile", {}).get("mode", "runtime")
    rows = yaml.safe_load((TARGETS / "ra_cmodel/cards.yaml").read_text())
    wanted = "for_state" if issue in ("iter_args_syntax", "induction_type") else issue
    words = set(re.findall(r"[a-z0-9_.]+", (query or "").lower()))
    ranked = []
    for row in rows:
        if row.get("workload", workload) != workload:
            continue
        if mode not in row.get("profiles", [mode]):
            continue
        if wanted:
            score = int(row["id"] == wanted)
        elif query:
            score = sum(
                key in words or (not key.isascii() and key in query)
                for key in row["keys"]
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
            if k not in ("keys", "profiles", "workload", "block")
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
    return retrieve(pack, workload, issue=issue) if issue else []
