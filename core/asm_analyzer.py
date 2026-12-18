"""Static kernel diagnostics. Sizes and PCs come from the linked ELF."""

import re
from collections import Counter, defaultdict, deque

MEM = re.compile(r"^(?:l[bhwd]u?|s[bhwd]|m[ls]s\.rm)$")
LABEL = re.compile(r"^([\w.$]+):")
INST = re.compile(r"^\s*([\da-f]+):\s+([\da-f]{4}(?:[\da-f]{4})?)\s+(\S+)(.*)")


def analyze_ame(build, disassembly, rois):
    groups = {
        "rmsnorm": ["ame_rmsnorm"],
        "mapping": ["ame_get_fused_mapping"],
        "expand": ["ame_expand_to_fused", "ame_expand_generic", "ame_expand_fast"],
        "sf": ["ame_expand_sf", "ame_expand_sf_fast"],
    }
    symbols = [name for roi in rois for name in groups[roi]]
    return analyze(sorted(build.glob("*.s")), disassembly, symbols)


def signature(text):
    return re.sub(r"0x[\da-f]+", lambda m: str(int(m[0], 16)), re.sub(r"\s+", "", text))


def analyze(assembly, disassembly, symbols):
    # Match loads in order within a function. Never infer that s0 is a frame
    # pointer solely from the register name (it can hold ordinary data).
    pending = defaultdict(deque)
    sites = []
    sizes = Counter()
    frames = {}
    func = None
    for file in assembly:
        func = None
        depth = 0
        for n, line in enumerate(file.read_text().splitlines(), 1):
            code, _, comment = line.partition("#")
            code = " ".join(code.split())
            label = LABEL.match(code)
            if label:
                block = label[1]
                marker = re.search(r"Depth=(\d+)", comment)
                depth = int(marker[1]) if marker else 0
                if not block.startswith("."):
                    func = block if block in symbols else None
                    if func:
                        frames[func] = 0
                continue
            if not func or not code or code.startswith("."):
                continue
            frame = re.match(r"addi sp,\s*sp,\s*-(\d+)", code)
            if frame:
                frames[func] = max(frames[func], int(frame[1]))
            op = code.split()[0]
            if not MEM.match(op):
                continue
            read = op.startswith(("l", "ml"))
            annotation = "Reload" if read else "Spill"
            stack = bool(re.search(r"\((sp|s0|fp)\)", code))
            evidence = annotation in comment
            site = dict(
                function=func,
                label=block,
                loop_depth=depth,
                line=n,
                text=code,
                comment=comment.strip(),
                kind="MemRead" if read else "MemWrite",
                stack_operand=stack,
                # Unannotated offsets are references, not proven allocator spills.
                reload=evidence and read,
                spill=evidence and not read,
                pc=None,
            )
            sites.append(site)
            pending[func, signature(code)].append(site)
    func = None
    for line in disassembly.read_text().splitlines():
        label = re.match(r"^[\da-f]+ <(.+)>:", line)
        if label:
            func = label[1] if label[1] in symbols else None
        inst = INST.match(line)
        if not func or not inst:
            continue
        sizes[len(inst[2]) // 2] += 1
        if MEM.match(inst[3]):
            matches = pending.get((func, signature(inst[3] + inst[4])))
            if matches:
                matches.popleft()["pc"] = hex(int(inst[1], 16))
    if not frames or not sizes:
        raise ValueError("no matching kernel assembly")
    summary = dict(
        static_insts=sum(sizes.values()),
        code_size_bytes=sum(n * c for n, c in sizes.items()),
        stack_frame_bytes=max(frames.values()),
        spills=sum(s["spill"] for s in sites),
        reloads=sum(s["reload"] for s in sites),
        MemRead=sum(s["kind"] == "MemRead" for s in sites),
        MemWrite=sum(s["kind"] == "MemWrite" for s in sites),
    )
    return dict(summary=summary, frames=frames, compressed_insts=sizes[2], sites=sites)


def asm_diff(a, b, top=5):
    if not a or not b:
        return None

    def change(key):
        return b["summary"][key] - a["summary"][key]

    def key(site):
        return site["function"], site["text"]

    old = Counter(key(s) for s in a["sites"] if s["reload"])
    new = []
    for site in b["sites"]:
        if not site["reload"]:
            continue
        if old[key(site)]:
            old[key(site)] -= 1
        else:
            new.append(site)
    # Prefer sites inside loops. Text matching discounts register-identical
    # moved loads but cannot establish an exact correspondence after allocation.
    new.sort(key=lambda s: -s.get("loop_depth", 0))
    return dict(
        code_size_bytes_delta=change("code_size_bytes"),
        stack_frame_bytes_delta=change("stack_frame_bytes"),
        spill_reload_delta=change("spills") + change("reloads"),
        spills_delta=change("spills"),
        reloads_delta=change("reloads"),
        new_stack_reloads_top_k=new[:top],
    )
