"""MLIR structure + Buddy parser/verifier. No lowering, linking or simulation."""

import hashlib
import json
from uuid import uuid4
import re
import subprocess
import time
from pathlib import Path

from core.knowledge import diagnostic_parser
from core.target_loader import dependencies
from core.target_guidance import syntax_issue


def structure(code):
    stack = []
    close = {"}": "{", ")": "(", "]": "["}
    for n, line in enumerate(code.splitlines(), 1):
        for token in re.finditer(r'//.*|"(?:\\.|[^"\\])*"|[][{}()]', line):
            c = token[0]
            if c in "({[":
                stack.append((c, n, token.start() + 1))
            elif c in close:
                if not stack or stack[-1][0] != close[c]:
                    return n, token.start() + 1, "unexpected " + c
                stack.pop()
    if stack:
        c, n, col = stack[-1]
        return n, col, "unclosed " + c


HINTS = {
    "unclosed_brace": "Balance delimiters at this opening.",
    "unexpected_brace": "Check the matching opening delimiter.",
    "ssa_redefined": "Rename the repeated SSA definition and its uses.",
    "yield_type_mismatch": "Match scf.yield arity and types to iter_args/results.",
    "type_mismatch": "Match operand types or cast explicitly.",
    "syntax": "Check operation syntax in mlir_idioms.",
}


def hint(kind, line, message):
    """Small parser hints derived from raw Buddy failures, never evaluated as input."""
    issue = syntax_issue(line, message)
    if issue == "while_signature":
        return "Use scf.while (%iv = %z) : (i64) -> i64 { ... } do { ... }"
    if issue == "iter_args_syntax":
        return "Use iter_args(%v = %z) -> (i64) : i64 for i64 state and IV."
    if issue == "induction_type":
        return "For an i64 IV put : i64 after the result types. Default is index."
    if issue == "cmpi_comma":
        return "Put a comma after the predicate: arith.cmpi sgt, %x, %y : i64"
    if issue == "alignment":
        return "Use <alignment = 1> for byte rows, before the type colon."
    return HINTS[kind]


def classify(message):
    s = message.lower()
    if s.startswith("unclosed "):
        return "unclosed_brace"
    if s.startswith("unexpected "):
        return "unexpected_brace"
    if any(
        phrase in s for phrase in ("redefinition", "already defined", "already in use")
    ):
        return "ssa_redefined"
    if "yield" in s or "iter_arg" in s:
        return "yield_type_mismatch"
    if "type" in s or "operand" in s:
        return "type_mismatch"
    return "syntax"


def check(source_path, pack, archive=None):
    start = time.monotonic()
    src = Path(source_path).resolve(strict=True)
    names = pack["toolchain"]["source_files"]
    files = [src / n for n in names] if src.is_dir() else [src]
    if any(p.name not in names or not p.is_file() for p in files):
        raise ValueError("expected declared MLIR file or complete candidate directory")
    inputs = {p.name: p.read_bytes() for p in files}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()}
    errors = []
    stage = "brace_check"

    def fail(name, log, issue=None):
        if archive:
            archive.mkdir(exist_ok=True, parents=True)
            (archive / (uuid4().hex + "-" + name + ".log")).write_bytes(log)
        lines = inputs[name].decode().splitlines()
        raw = log.decode(errors="replace")
        causes = [issue] if issue else re.findall(r":(\d+):(\d+): error: (.*)", raw)
        note = re.search(r":(\d+):(\d+): note: (.*)", raw)
        seen = set()
        for n, col, message in causes or [(0, 0, raw or "verifier failed")]:
            n, col = int(n), int(col)
            kind = classify(message)
            if (n, kind) in seen:
                continue
            seen.add((n, kind))
            context = "\n".join(lines[max(0, n - 2) : n])
            err = dict(
                file=name,
                line=n,
                col=col,
                error_kind=kind,
                message=message[:140],
                snippet_3lines=[
                    line.strip()[:72] for line in lines[max(0, n - 2) : n + 1]
                ],
                quick_fix_hint=hint(kind, context, message),
            )
            # Preserve the first match before the transport truncates snippets.
            if not errors and pack["target_id"] == "ra_cmodel":
                err["syntax_issue"] = syntax_issue(context, message)
            if not errors and note:
                err["note"] = dict(
                    line=int(note[1]), col=int(note[2]), message=note[3][:65]
                )
            errors.append(err)
            if len(errors) == 3:
                break
        # Leave room for transport status, hashes and budget. Count escaped bytes.
        while len(json.dumps(errors).encode()) > 450:
            if len(errors) > 1:
                errors.pop()
            else:
                for key in ("message", "snippet_3lines"):
                    err = errors[0]
                    value = err[key]
                    err[key] = (
                        [v[: len(v) // 2] for v in value]
                        if isinstance(value, list)
                        else value[: len(value) // 2]
                    )
                if "note" in err:
                    err["note"].pop("message", None)

        if errors and stage == "mlir_verify":
            err = errors[0]
            parsed = diagnostic_parser.parse(raw, "\n".join(lines))
            if err["error_kind"] != "ssa_redefined":
                answer = diagnostic_parser.feedback(parsed, pack["target_id"])
                if note and int(note[1]) == err["line"] and int(note[2]) == err["col"]:
                    err.pop("note", None)
                elif note:
                    err["note"] = dict(line=int(note[1]), col=int(note[2]))
                err["snippet_3lines"] = [
                    answer.pop("source_line").split("//")[0].strip()[:100]
                ]
                err.update(answer)
                if "rule" in err:
                    if "conversions" in err:
                        err["conversions"] = {
                            f["op"]
                            if f.get("condition") == "nonzero"
                            else f.get("condition", f["op"]): f["example"]
                            for f in err["conversions"]
                        }
                    err["quick_fix_hint"] = err.pop("rule")
                    err["message"] = (
                        f"got: {err['got_type']}, expected: {err['expected_type']}"
                    )
                else:
                    err["message"] = parsed["raw_error"][:130]
                    if "template" in err:
                        err["quick_fix_hint"] = "Check the verified template."

    for name, raw in inputs.items():
        issue = structure(raw.decode())
        if issue:
            fail(
                name,
                (f"{name}:{issue[0]}:{issue[1]}: error: {issue[2]}\n").encode(),
                issue,
            )
            break
    if not errors:
        stage = "mlir_verify"
        for name, raw in inputs.items():
            tool = dependencies(pack) / pack["toolchain"]["precheck"]
            p = subprocess.run(
                [tool, "-", "-o", "/dev/null"],
                input=raw,
                capture_output=True,
                timeout=2,
            )
            if p.returncode:
                fail(name, p.stderr)
                break
    return {
        "pass": not errors,
        "stage": stage,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
        "errors": errors,
        "source_sha256": hashes,
    }
