"""Mine TableGen declarations and independently parse short lit/kernel examples."""

import argparse
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys


if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.knowledge.schema import OpEntry
from core.target_loader import ROOT, dependencies, load_target

FILES = {
    "scf": "SCF/IR/SCFOps.td",
    "arith": "Arith/IR/ArithOps.td",
    "func": "Func/IR/FuncOps.td",
    "memref": "MemRef/IR/MemRefOps.td",
    "llvm": "LLVMIR/LLVMOps.td",
    "vector": "Vector/IR/VectorOps.td",
}
OP = re.compile(r"(?<![!%#@\w.])(?:arith|func|scf|memref|llvm|ame|vector)\.[\w.]+")
# The compiler may accept instructions outside the guest execution policy.
UNSAFE = re.compile(
    r"memref\.dma_|inline_asm|inttoptr|ptrtoint|call_intrinsic|llvm\.intr\.|vector<|!llvm\.vec|!llvm\.struct|llvm\.mlir\.global|llvm\.atomic|llvm\.fence|llvm\.trap|llvm\.unreachable|unregistered|\b(?:gpu|math|cf|tensor|vector|affine|test|complex|linalg|ub|index)\."
)


# Keep vector examples scoped to the integer subset. The generic miner still
# excludes vector operands so they cannot leak into shared scalar templates.
VECTOR_EXAMPLES = {
    "vector.extract": (
        "%v: vector<8xi32>, %i: index",
        "%r = vector.extract %v[%i] : i32 from vector<8xi32>",
    ),
    "vector.insert": (
        "%v: vector<8xi32>, %i: index, %x: i32",
        "%r = vector.insert %x, %v[%i] : i32 into vector<8xi32>",
    ),
    "vector.load": (
        "%a: memref<32xi8>, %i: index",
        "%r = vector.load %a[%i] : memref<32xi8>, vector<16xi8>",
    ),
    "vector.store": (
        "%a: memref<32xi8>, %i: index, %v: vector<16xi8>",
        "vector.store %v, %a[%i] : memref<32xi8>, vector<16xi8>",
    ),
    "vector.broadcast": ("%x: i32", "%r = vector.broadcast %x : i32 to vector<8xi32>"),
    "vector.bitcast": (
        "%v: vector<8xi32>",
        "%r = vector.bitcast %v : vector<8xi32> to vector<32xi8>",
    ),
    "llvm.extractelement": (
        "%v: vector<8xi32>, %i: i32",
        "%r = llvm.extractelement %v[%i : i32] : vector<8xi32>",
    ),
    "llvm.insertelement": (
        "%v: vector<8xi32>, %i: i32, %x: i32",
        "%r = llvm.insertelement %x, %v[%i : i32] : vector<8xi32>",
    ),
}


def definitions(source, buddy, toolchain, manifest):
    include = source / "mlir/include"
    td = {k: include / "mlir/Dialect" / v for k, v in FILES.items()}
    td["ame"] = buddy / "midend/include/Dialect/AME/AME.td"
    allowed = manifest["allow"] + sum(manifest["workload_allow"].values(), [])
    for dialect, path in td.items():
        data = json.loads(
            subprocess.check_output(
                [
                    toolchain / "bin/llvm-tblgen",
                    "-I",
                    include,
                    "-I",
                    toolchain / "include",
                    "--dump-json",
                    path,
                ]
            )
        )
        for name in data["!instanceof"]["Op"]:
            row = data[name]
            if data[row["opDialect"]["def"]]["name"] != dialect:
                continue
            op = dialect + "." + row["opName"]
            if dialect == "ame" and not any(
                re.fullmatch(p, x) for p in allowed for x in (op, row["opName"])
            ):
                continue
            if dialect == "vector" and op not in VECTOR_EXAMPLES:
                continue
            if op not in VECTOR_EXAMPLES and UNSAFE.search(op):
                continue

            def types(field):
                constraints = []
                for value, arg in row[field]["args"]:
                    name = value["printable"]
                    if name.startswith("anonymous_"):
                        record = data[name]
                        name = record.get("summary") or record["!superclasses"][-1]
                    constraints.append(name + (":$" + arg if arg else ""))
                return constraints

            yield OpEntry(
                op,
                dialect,
                " ".join((row["assemblyFormat"] or "custom parser").split()),
                types("arguments"),
                types("results"),
                [],
            )


def mine(path, ref):
    text = path.read_text(errors="replace")
    lines = [x.split("//")[0].strip() for x in text.splitlines()]
    aliases = {
        line.split()[0]: line.replace(", 8, 8>", ", 4, 4>")
        for line in lines
        if re.match(r"!\w+ = !llvm.target", line)
    }
    for i, line in enumerate(lines):
        if not line:
            continue
        src = f"{ref}#L{i + 1}"
        # Single typed kernel operations become self-contained by turning
        # free SSA operands into function arguments.
        m = re.fullmatch(r"(?:%\w+ = )?ame\.[\w.]+ (.*?) : \(([^)]*)\) -> .+", line)
        if m:
            args = dict(zip(m[1].split(", "), m[2].split(", ")))
            if all(re.fullmatch(r"%\w+", k) for k in args):
                params = ", ".join(k + ": " + v for k, v in args.items())
                code = f"func.func @example({params}) {{\n  {line}\n  return\n}}"
                yield (
                    src,
                    "\n".join(
                        [
                            v
                            for k, v in aliases.items()
                            if k in args.values() or k in line.split("->")[-1]
                        ]
                        + [code]
                    ),
                )
        if re.match(r"(?:func|llvm)\.func @", line):
            block = []
            for child in lines[i : i + 13]:
                if child:
                    block.append(child)
                if child == "}" and " ".join(block).count("{") == " ".join(block).count(
                    "}"
                ):
                    break
            else:
                continue
            code = "\n".join(block).replace(":\n(", ": (")
            if "ame." in code:
                code = "\n".join([v for k, v in aliases.items() if k in code] + [code])
            yield src, code
        if not ref.startswith(ROOT.name + "/"):
            continue
        m = re.fullmatch(
            r"%\w+ = (arith\.\w+|llvm\.\w+) (.+) : (i\d+|index)(?: to (i\d+|index))?",
            line,
        )
        if m and not re.search(r"[@#!]", line):
            args = dict.fromkeys(re.findall(r"%\w+", m[2]))
            params = ", ".join(
                a + ": " + ("i1" if m[1] == "arith.select" and j == 0 else m[3])
                for j, a in enumerate(args)
            )
            yield src, f"func.func @example({params}) {{\n  {line}\n  return\n}}"


def sources(buddy, llvm):
    for parent, patterns in (
        (ROOT, ["candidates/accepted*/*.mlir", "targets/ra_cmodel/**/*.mlir"]),
        (
            buddy,
            [
                "tests/Conversion/ame-*.mlir",
                "tests/Dialect/**/*.mlir",
                "test/Dialect/**/*.mlir",
            ],
        ),
        (
            llvm,
            [
                f"mlir/test/Dialect/{d}/**/*.mlir"
                for d in ("Func", "SCF", "Arith", "LLVMIR", "LLVM", "MemRef")
            ],
        ),
    ):
        for pattern in patterns:
            for path in sorted(parent.glob(pattern)):
                if "invalid" not in path.name:
                    yield from mine(
                        path, parent.name + "/" + str(path.relative_to(parent))
                    )
    native = ROOT / "targets/ra_cmodel/soc/matmul.mlir"
    call = next(s.strip() for s in native.read_text().splitlines() if "func.call" in s)
    names = re.findall(r"%\w+", call)
    params = ", ".join(n + ": " + t for n, t in zip(names, ["!llvm.ptr"] * 3 + ["i64"]))
    yield (
        str(native.relative_to(ROOT)),
        f"func.func private @helper(!llvm.ptr,!llvm.ptr,!llvm.ptr,i64)\nfunc.func @probe({params}) {{\n  {call.replace('@ako_ztt', '@helper')}\n  return\n}}",
    )
    for topic in ("mlir_idioms", "scf_idioms"):
        p = ROOT / f"targets/ra_cmodel/docs/{topic}.md"
        block = (
            p.read_text()
            .split("\x60\x60\x60mlir\n")[1]
            .split("\x60\x60\x60")[0]
            .strip()
        )
        block = block.replace("{\n^bb0", "{ ^bb0").replace("i64\n} do", "i64 } do")
        yield (
            str(p.relative_to(ROOT)),
            "func.func @probe(%n: i64, %z: i64, %one: i64) {\n" + block + "\nreturn }",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = dependencies(load_target("ra_cmodel"))
    parser.add_argument("--buddy", type=Path, default=base / "buddy-mlir")
    parser.add_argument("--llvm", type=Path, default=base / "llvm-project")
    parser.add_argument(
        "--out", type=Path, default=ROOT / "core/knowledge/op_registry.json"
    )
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    pack = load_target("ra_cmodel")
    tc = pack["toolchain"]
    opt = base / tc["precheck"]
    toolchain = (base / tc["compiler"]).parents[1]
    manifest = load_target("ame_current")["isa_manifest"]
    entries = {
        e.op_name: e for e in definitions(args.llvm, args.buddy, toolchain, manifest)
    }
    cases = defaultdict(dict)
    for op, e in entries.items():
        ref = "llvm-project/mlir/include/mlir/Dialect/" + FILES.get(e.dialect, "")
        if op in VECTOR_EXAMPLES:
            argspec, statement = VECTOR_EXAMPLES[op]
            cases[op][
                f"func.func @example({argspec}) {{\n  {statement}\n  return\n}}"
            ] = ref + "#" + op
        fmt = e.assembly_format
        if e.dialect in ("llvm", "arith") and fmt.startswith("$lhs "):
            for t in ("i64", "f32"):
                code = f"func.func @example(%x: {t}, %y: {t}) {{\n  %z = {op} %x, %y : {t}\n  return\n}}"
                cases[op][code] = ref + "#" + op
        if e.dialect == "llvm" and fmt.startswith("$arg ") and "to" in fmt:
            for src, dst in [
                ("i32", "i64"),
                ("i64", "i32"),
                ("f32", "f64"),
                ("f64", "f32"),
                ("f32", "i32"),
                ("i32", "f32"),
            ]:
                code = f"func.func @example(%x: {src}) {{\n  %z = {op} %x : {src} to {dst}\n  return\n}}"
                cases[op][code] = ref + "#" + op
    for ref, code in sources(args.buddy, args.llvm):
        if len(code) > 620 or len(code.splitlines()) > 8 or UNSAFE.search(code):
            continue
        ops = set(OP.findall(code))
        if any(op.startswith("ame.") and op not in entries for op in ops):
            continue
        for op in ops.intersection(entries):
            if ("ame." in code) != op.startswith("ame."):
                continue
            cases[op].setdefault(code, ref)
    # Reuse only previously verified examples under the identical compiler binary.
    cache = (
        ROOT / "build" / ("verified-" + sha256(opt.read_bytes()).hexdigest() + ".json")
    )
    cache.parent.mkdir(exist_ok=True)
    checked = {} if args.fresh or not cache.exists() else json.loads(cache.read_text())
    for op, e in sorted(entries.items()):

        def rank(code):
            return (
                op.startswith("scf.") and "docs/" not in cases[op][code],
                "accepted" not in cases[op][code],
                len(code),
            )

        for code in sorted(cases[op], key=rank)[:24]:
            key = sha256(code.encode()).hexdigest()
            if key not in checked:
                checked[key] = (
                    subprocess.run(
                        [opt, "-", "-o", "/dev/null"],
                        input=code.encode(),
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    ).returncode
                    == 0
                )
            if checked[key]:
                e.minimal_examples.append(
                    dict(code=code, source_ref=cases[op][code], verified=True)
                )
                if len(e.minimal_examples) == 2:
                    break
    missing = [
        op
        for op in VECTOR_EXAMPLES
        if op not in entries or not entries[op].minimal_examples
    ]
    if missing:
        raise ValueError(f"unverified vector examples: {missing}")
    cache.write_text(json.dumps(checked))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {k: asdict(v) for k, v in sorted(entries.items())},
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    for d in (*FILES, "ame"):
        group = [e for e in entries.values() if e.dialect == d]
        print(d, len(group), sum(bool(e.minimal_examples) for e in group))


if __name__ == "__main__":
    main()
