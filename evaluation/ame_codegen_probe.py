"""Offline AME copy probe for the v2 expand and matmul kernels.

Run from the AKO4ALL root: python3 -m evaluation.ame_codegen_probe FILE.mlir
Advisory only. Never links, runs, ranks, or changes an evaluation.
"""

import argparse
from collections import Counter
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from core.auditor import audit_source
from core.precheck import check
from core.target_loader import workload_target
from backends.gem5.codegen import compile_asm

WORKLOADS = {"matmul.mlir": "ame_matmul", "expand_to_fused.mlir": "expand_tail"}
OPS = ("mgettyp", "agettyp", "mss.1r", "mls.1r")


def advisory_refs(source, symbol):
    """Line-oriented use-def leads only, after a matched physical transfer."""
    scopes = [{}]
    blocks = [0]
    loops = [False]
    active = False
    refs, uses = [], {}
    for n, raw in enumerate(source.splitlines(), 1):
        line = raw.partition("//")[0].strip()
        fn = re.search(r"func\.func\s+(?:private\s+)?@([\w.$]+)", line)
        if fn:
            active = fn[1] == symbol
            scopes, loops, blocks = [{}], [False], [n]
        if not active:
            continue
        if line.startswith("}") and len(scopes) > 1:
            scopes.pop()
            blocks.pop()
            loops.pop()
        op = re.search(
            r"\bame\.(?:mls\.rm|mmov\.m\.a|mzero\.2d\.(?:acc|m)|mmulacc\.2d|mornot\.ew|mprefixadd\.row)\s+(%[\w.$-]+)",
            line,
        )
        if op:
            name = op[1]
            definition = next((s[name] for s in reversed(scopes) if name in s), None)
            if definition:
                start, depth, producer = definition
                if sum(loops) > depth:
                    refs.append((n, "loop_invariant_dest_state_overwritten"))
                if producer in ("msettyp", "asettyp"):
                    uses.setdefault((start, blocks[-1]), []).append(n)
        result = re.match(r"(%[\w.$-]+)\s*=\s*ame\.([\w.]+)", line)
        if result:
            scopes[-1][result[1]] = (n, sum(loops), result[2])
        if line.endswith("{"):
            scopes.append({})
            blocks.append(n)
            loops.append(bool(re.search(r"scf\.(for|while)\b|\}\s*do\b", line)))
    for lines in uses.values():
        if len(lines) > 1:
            refs.extend((n, "shared_tied_dest_state") for n in lines)
    return [dict(line=n, reason=r, confidence="advisory") for n, r in sorted(refs)[:8]]


def suggest(source, symbol, counts):
    # One-line source locations are leads only. Never reject from SSA names.
    uses = {}
    in_func = False
    for n, line in enumerate(source.splitlines(), 1):
        line = line.partition("//")[0]
        fn = re.search(r"func\.func\s+(?:private\s+)?@([\w.$]+)", line)
        if fn:
            in_func = fn[1] == symbol
        if in_func:
            use = re.search(
                r"\bame\.(?:mls\.rm|mmov\.m\.a|mzero\.2d\.acc)\s+(%[\w.$-]+)", line
            )
            if use:
                uses.setdefault(use[1], []).append(n)
    repeated = {s: ns[:4] for s, ns in uses.items() if len(ns) > 1}
    if repeated and symbol == "ame_matmul":
        hint = (
            "Check repeated tied destinations. Give A, B and output separate "
            "msettyp results. A shared dtype scalar is fine."
        )
    elif symbol == "ame_expand_generic":
        hint = (
            "Check mls.rm's first operand. Carry the loaded tile through "
            "block iter_args/yield and enclosing loops that reuse the seed. "
            "A seed per route can still be live across blocks."
        )
    elif symbol == "ame_matmul" and counts["agettyp"]:
        hint = (
            "Check ACC and matrix seeds live across iterations. Keep asettyp, "
            "A and output setup inside the loop. Try hoisting only the "
            "read-only shared B setup/load for tiles >= 1."
        )
    else:
        hint = (
            "Check tied destination lifetimes and register pressure. "
            "Compare the pre-XAME physical COPY and spill/reload pseudos."
        )
    return {s[:48]: ns[:4] for s, ns in list((repeated or uses).items())[:4]}, hint


def diagnose(source, asm, manifest):
    counts = {}
    first = {}
    symbol = None
    for n, line in enumerate(asm.splitlines(), 1):
        code = line.partition("#")[0].strip()
        if code.endswith(":") and not code.startswith("."):
            symbol = code[:-1]
        if not symbol or not re.fullmatch(manifest["kernel_symbol"], symbol):
            continue
        op = code.split(None, 1)[0] if code else ""
        if op in OPS:
            counts.setdefault(symbol, Counter())[op] += 1
            first.setdefault(symbol, n)
    findings = []
    for symbol, c in counts.items():
        if not (c["mss.1r"] and c["mls.1r"]):
            continue
        blocked = [
            op
            for op in c
            if any(re.fullmatch(p, op) for p in manifest["deny"])
            or not any(re.fullmatch(p, op) for p in manifest["allow"])
        ]
        if not blocked:
            continue
        sites, hint = suggest(source, symbol, c)
        findings.append(
            dict(
                kind="ame_register_transfer",
                function=symbol,
                asm_line=first[symbol],
                static_counts=dict(c),
                disallowed=blocked,
                possible_tied_uses=sites,
                advisory_source_refs=advisory_refs(source, symbol),
                quick_fix_hint=hint,
            )
        )
    return findings


def probe(path):
    path = Path(path)
    if path.name not in WORKLOADS:
        raise ValueError("expected matmul.mlir or expand_to_fused.mlir")
    pack = workload_target("ame_current", WORKLOADS[path.name])
    manifest = pack["isa_manifest"]
    raw = path.read_bytes()
    with TemporaryDirectory() as tmp:
        # Check and lower exactly the same bytes. Only the selected kernel is probed.
        snapshot = Path(tmp) / path.name
        snapshot.write_bytes(raw)
        result = check(snapshot, pack)
        if not result["pass"]:
            return dict(status="error", stage=result["stage"], errors=result["errors"])
        meta = dict(source_sha256=result["source_sha256"])
        try:
            audit_source(
                snapshot.parent,
                dict(manifest, inputs={path.name: manifest["inputs"][path.name]}),
            )
        except ValueError as exc:
            return dict(**meta, status="error", stage="audit_source", reason=str(exc))
        try:
            asm = compile_asm(snapshot, pack).decode()
        except (OSError, subprocess.SubprocessError) as exc:
            return dict(
                **meta, status="error", stage="codegen_probe", reason=str(exc)[:300]
            )
    findings = diagnose(raw.decode(), asm, manifest)
    return dict(
        **meta,
        stage="codegen_probe",
        status="warning" if findings else "no_match",
        findings=findings[:3],
        finding_count=len(findings),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    try:
        result = probe(parser.parse_args().source)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        result = dict(status="error", stage="input_or_precheck", reason=str(exc)[:300])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result["status"] == "error" else 0)
