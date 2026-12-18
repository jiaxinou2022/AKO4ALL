"""MLIR structure + Buddy parser/verifier. No lowering, linking or simulation."""

import hashlib
import re
import subprocess
import time
from pathlib import Path

from core.target_loader import dependencies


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


def check(source_path, pack):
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

    def fail(name, n, col, message):
        lines = inputs[name].decode().splitlines()
        errors.append(
            dict(
                file=name,
                line=n,
                col=col,
                message=message[:240],
                snippet=lines[n - 1][:180] if 0 < n <= len(lines) else "",
            )
        )

    for name, raw in inputs.items():
        issue = structure(raw.decode())
        if issue:
            fail(name, *issue)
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
                message = p.stderr.decode(errors="replace")
                m = re.search(r":(\d+):(\d+): error: (.*)", message)
                if m:
                    fail(name, int(m[1]), int(m[2]), m[3])
                    note = re.search(r":(\d+):(\d+): note: (.*)", message)
                    if note:
                        errors[-1]["note"] = dict(
                            line=int(note[1]), col=int(note[2]), message=note[3][:140]
                        )
                else:
                    fail(name, 0, 0, message or f"verifier exit {p.returncode}")
                break
    return {
        "pass": not errors,
        "stage": stage,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
        "errors": errors,
        "source_sha256": hashes,
    }
