"""Assembly-only entry to the fixed build recipe. Cache never supplies objects."""

import hashlib
import hmac
import json
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from core.auditor import digest
from core.target_loader import dependencies
from evaluation.benchmark.suite import secret

SCRIPT = Path(__file__).with_name("special.sh").resolve()


def environment(deps, source, build):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("AME_", "BUDDY_", "LLVM_", "PYTHONOPTIMIZE"))
    }
    env.update(
        AME_DEPS_ROOT=str(deps),
        AME_BUILD_DIR=str(build),
        AME_KERNEL_SOURCE_DIR=str(source),
    )
    return env


@lru_cache(maxsize=24)
def version(path, size, mtime, inode, ctime):
    # Bind to the binary even for local builds with identical version strings.
    label = subprocess.check_output([path, "--version"], timeout=3, text=True)
    return str(path), size, mtime, inode, ctime, label


def cache_key(source, pack):
    tc = pack["toolchain"]
    deps = dependencies(pack)
    tools = (deps / tc["precheck"]).parent
    versions = {}
    for name in ("buddy-opt", "buddy-translate", "buddy-llc"):
        tool = tools / name
        stat = tool.stat()
        versions[name] = version(
            tool, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns
        )
    payload = [
        source.name,
        digest(source),
        versions,
        pack["target_id"],
        tc,
        digest(SCRIPT),
        digest(deps / tc["project"] / "scripts/env.sh"),
        pack["isa_manifest"],
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def compile_asm(source, pack):
    deps = dependencies(pack)
    project = deps / pack["toolchain"]["project"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["bash", SCRIPT, "probe", source.stem],
            cwd=project,
            env=environment(deps, source.parent, tmp),
            capture_output=True,
            timeout=15,
            check=True,
        )
        return (Path(tmp) / source.with_suffix(".s").name).read_bytes()


def assembly(source, pack, task, *, generate):
    key = cache_key(source, pack)
    folder = task / ".codegen-cache"
    path = folder / key

    def sign(raw):
        return hmac.digest(secret(), b"ako-asm-v1:" + key.encode() + raw, "sha256")

    if path.is_file():
        data = path.read_bytes()
        if hmac.compare_digest(data[:32], sign(data[32:])):
            return data[32:], True
    if not generate:
        return None, False
    raw = compile_asm(source, pack)
    folder.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(sign(raw) + raw)
    Path(f.name).replace(path)
    return raw, False
