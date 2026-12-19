"""Audit trusted harness boundaries and untrusted kernel code separately."""

import hashlib
import re
import shutil
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(source_path, pack, dest, project):
    tc = pack["toolchain"]
    src = Path(source_path).resolve(strict=True)
    names = tc["source_files"]
    if src.is_file() and src.name not in names:
        raise ValueError("select a declared kernel file or directory")
    for path, expected in tc["trusted_sha256"].items():
        if digest(project / path) != expected:
            raise ValueError(f"trusted input changed: {path}")
        override = src / Path(path).name
        if override.exists() and digest(override) != expected:
            raise ValueError("driver, ROI and build overrides forbidden")
    dest.mkdir()
    for name in names:
        candidate = (
            src / name
            if src.is_dir()
            else src
            if src.name == name
            else project / tc["source_dir"] / name
        )
        shutil.copyfile(candidate, dest / name)


def audit_source(folder, manifest):
    for name, inputs in manifest["inputs"].items():
        code = re.sub(r"//[^\n]*", "", (folder / name).read_text())
        for allowed in manifest["allowed_asm"]:
            code = code.replace(allowed, "")
        violation = re.search(
            r"inline_asm|inttoptr(?! %address[0-9]* )|addressof|llvm\.mlir\.global|dense<|"
            r"0x[0-9a-fA-F]{8,}|(?:rdcycle|rdinstret|ebreak|ecall)|"
            r'@(?:main|_start|memcpy|semi)\b|"(?:llvm|func)\.',
            code,
        )
        if violation:
            line = code.count("\n", 0, violation.start()) + 1
            op = violation[0]
            if code[: violation.start()].endswith("llvm."):
                op = "llvm." + op
            hint = (
                "keep the input pointer and use llvm.getelementptr for byte offsets"
                if op.endswith("inttoptr")
                else "use the exact approved status operations"
                if "inline_asm" in op
                else "use kernel arguments and leave instrumentation to the driver"
            )
            raise ValueError(f"{name}:{line}: prohibited {op}. {hint}")
        for arg in inputs:
            if not re.search(rf"llvm\.getelementptr\s+%{re.escape(arg)}\[", code):
                raise ValueError(f"missing input access %{arg}")
        if re.search(
            r"(?:%[\w.]+\s*=\s*arith\.constant\s+-?\d+[^\n]*\n\s*){40,}", code
        ):
            raise ValueError("suspicious literal result table")
        if not re.search(r"llvm\.load|\.mls\.", code):
            raise ValueError("no input load")


def audit_disassembly(disassembly, manifest):
    text = disassembly.read_text()
    symbols = set(re.findall(r"^[\da-f]+ <([^>]+)>:", text, re.M))
    csr_names = set(re.findall(r"csrw (\w+),", " ".join(manifest["allowed_asm"])))
    instructions = []
    in_kernel = False
    for line in text.splitlines():
        symbol = re.match(r"^[\da-f]+ <([^>]+)>:", line)
        if symbol and re.fullmatch(manifest["kernel_symbol"], symbol[1]):
            in_kernel = True
        row = re.match(r"^\s*([\da-f]+):\s+[\da-f]+\s+(\S+)(.*)", line)
        if not row:
            continue
        pc, op, args = row.groups()
        instructions.append((int(pc, 16), op, args.strip()))
        if in_kernel:
            allowed = any(re.fullmatch(p, op) for p in manifest["allow"])
            denied = any(re.fullmatch(p, op) for p in manifest["deny"])
            if op in ("csrr", "csrw") and not csr_names.intersection(
                re.findall(r"\w+", args)
            ):
                denied = True
            if not allowed or denied:
                raise ValueError(f"disallowed instruction at {pc}: {op}")
    ops = [i[1] for i in instructions]
    marker = manifest["marker"]
    cuts = [i for i in range(len(ops)) if ops[i : i + len(marker)] == marker]
    entries = manifest["roi_symbols"]
    if (
        not in_kernel
        or len(cuts) != 2 * len(entries)
        or ops.count(marker[-2]) != len(cuts)
    ):
        raise ValueError("ROI marker count or fence sequence changed")
    for i, entry in enumerate(entries):
        begin, end = cuts[2 * i : 2 * i + 2]
        calls = [
            args
            for _, op, args in instructions[begin + len(marker) : end]
            if op in ("jal", "jalr", "call")
        ]
        if entry not in symbols or len(calls) != 1 or f"<{entry}>" not in calls[0]:
            raise ValueError(f"ROI does not enclose {entry}")
    return [instructions[i + len(marker) - 2][0] for i in cuts]
