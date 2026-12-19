import re
from collections import defaultdict

from backends.base import CanonicalMetrics


def parse_stats(path, mapping, rois):
    blocks = []
    for part in path.read_text().split("Begin Simulation Statistics")[1:]:
        blocks.append(
            {
                m[1]: int(m[2])
                for m in re.finditer(r"^(\S+)\s+(\d+)(?:\s|$)", part, re.M)
            }
        )
    if len(blocks) != 2 * len(rois) + 1:
        raise ValueError("missing ROI snapshots")

    def delta(key):
        if any(key not in b for b in blocks[:-1]):
            return None
        return sum(b[key] - a[key] for a, b in zip(blocks[::2], blocks[1::2]))

    cycles = sum(int(r[1]) for r in rois)
    if cycles <= 0 or delta(mapping["roi_cycles"]) != cycles:
        raise ValueError("guest ROI disagrees with counter snapshots")
    prefix = mapping["isa_mix"]
    total = delta(prefix + "total")
    mix = {}
    for key in blocks[0]:
        if key.startswith(prefix) and key != prefix + "total":
            count = delta(key)
            if count and total:
                mix[key[len(prefix) :]] = count / total
    committed = delta(mapping["committed_insts"])
    counts = {k: delta(prefix + k) for k in mapping["op_classes"]}
    matrix = [delta(prefix + k) for k in mapping["matrix_classes"]]
    counts.update(
        committed_branches=delta(mapping.get("committed_branches")),
        mispredicted_branches=delta(mapping.get("mispredicted_branches")),
        AME=sum(matrix) if None not in matrix else None,
        committed_insts=committed,
        op_class_total=total,
    )
    mem = {k: delta(v) for k, v in mapping["memory"].items()}
    volume = None
    if mem["read_bytes"] is not None and mem["write_bytes"] is not None:
        volume = mem["read_bytes"] + mem["write_bytes"]
    fetch = mem["instruction_bytes"]
    writes = mem["write_bytes"]
    reads = (
        mem["read_bytes"] - fetch if None not in (mem["read_bytes"], fetch) else None
    )
    share = fetch / volume if volume and fetch is not None else None
    traffic = dict(
        ifetch_bytes=fetch,
        data_read_bytes=reads,
        data_write_bytes=writes,
        data_bytes=reads + writes if None not in (reads, writes) else None,
        total_dram_bytes=volume,
        ifetch_share=share,
    )
    counters = {
        k: delta(mapping.get(k))
        for k in (
            "fetch_starved_cycles",
            "mem_wait_cycles",
            "ame_busy_cycles",
            "dep_stall_cycles",
        )
    }
    busy = counters["ame_busy_cycles"]
    overlap = delta(mapping.get("ame_overlap_cycles"))
    if any(v is not None and not 0 <= v <= cycles for v in counters.values()) or (
        overlap is not None and (busy is None or not 0 <= overlap <= busy)
    ):
        raise ValueError("invalid ROI active cycles")
    stalls = None
    if None not in counters.values():
        other = cycles - sum(counters.values())
        if other < 0:
            raise ValueError("overlapping ROI categories")
        stalls = dict(**counters, other_or_active_cycles=other)
    return CanonicalMetrics(
        cycles,
        sum(int(r[2]) for r in rois),
        volume,
        active_cycles={"matrix_ame": busy} if busy is not None else {},
        overlap_cycles=overlap,
        stalls=stalls,
        isa_mix=mix,
        memory=mem,
        ifetch_bytes=fetch,
        data_read_bytes=reads,
        data_write_bytes=writes,
        total_dram_bytes=volume,
        ifetch_share=share,
        committed_insts=committed,
        inst_counts=counts,
        traffic_breakdown=traffic,
    )


def events(path, start, period):
    rows = []
    for line in path.read_text().splitlines():
        m = re.match(r"\s*(\d+):.*? (0x[\da-f]+)\s*:\s*(\S+).*?:\s*(\w+)", line)
        if m:
            rows.append(
                dict(cycle=(int(m[1]) - start) // period, pc=m[2], op=m[3], unit=m[4])
            )
    return rows


def hotspots(rows, dis, reloads=()):
    by_pc = defaultdict(lambda: {"samples": 0, "gap_cycles": 0})
    lines = {}
    symbol = None
    for line_no, line in enumerate(dis.read_text().splitlines(), 1):
        label = re.match(r"^[\da-f]+ <(.+)>:", line)
        if label:
            symbol = label[1]
        inst = re.match(r"^\s*([\da-f]+):", line)
        if inst:
            lines[hex(int(inst[1], 16))] = (symbol, line_no, " ".join(line.split()[2:]))
    previous = None
    for row in rows:
        pc = row["pc"]
        item = by_pc[pc]
        item["samples"] += 1
        if previous is not None:
            item["gap_cycles"] += row["cycle"] - previous
        previous = row["cycle"]
        func, number, asm = lines.get(pc, (None, None, None))
        item.update(
            execution_count=item["samples"],
            disassembly=asm,
            is_stack_reload=pc in reloads if func else None,
        )
        item.update(pc=pc, op=row["op"], symbol=func, disassembly_line=number)
    return sorted(by_pc.values(), key=lambda x: -x["gap_cycles"])
