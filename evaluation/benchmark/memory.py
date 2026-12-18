"""Read gem5 Atomic physical requests only inside the marked guest intervals."""

import re

ACCESS = re.compile(
    r"global: (Read|Write) from cpu\.data of size (\d+) on address (0x[0-9a-f]+)"
)


def check(folder, rois):
    log = (folder / "gem5.log").read_text()
    stamp = int(re.search(r"STAMP (\d+)", log)[1])
    low, high = map(int, re.search(r"STACK (\d+) (\d+)", log).groups())
    ranges = [tuple(map(int, r)) for r in re.findall(r"BUFFER (\d+) (\d+) ([01])", log)]
    if not ranges:
        raise ValueError("no guard address map")
    count = marks = stack = 0
    with (folder / "access.log").open() as stream:
        for line in stream:
            hit = ACCESS.search(line)
            if not hit:
                continue
            op, size, addr = hit.groups()
            addr = int(addr, 16)
            end = addr + int(size)
            if addr == stamp and op == "Write":
                marks += 1
            elif marks % 2:
                if low <= addr < end <= high:
                    stack += 1
                    continue
                if not any(
                    a <= addr < end <= a + n and (op == "Read" or not protected)
                    for a, n, protected in ranges
                ):
                    raise ValueError(f"illegal {op} address={addr:#x} size={size}")
                count += 1
    if marks != 2 * rois or not count:
        raise ValueError(f"incomplete access trace ({marks} stamps, {count} accesses)")
    return dict(buffer_requests=count, stack_requests=stack, stack_objects="unverified")
