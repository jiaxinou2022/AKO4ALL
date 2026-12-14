"""Byte-exact host oracle for the three published row-major MoE cases."""

import random
import struct
from itertools import accumulate

MAGIC = 0x414D454D4F453031


def pack(fmt, values):
    return struct.pack(f"<{len(values)}{fmt}", *values)


def generate(spec, seed=42):
    n, k, width, *extra = spec["shapes"]
    size = n * k
    rng = random.Random(seed)
    if spec["roi"] == ["mapping"]:
        experts, alignment = width, extra[0]
        capacity = size + (alignment - 1) * experts
        head = [1, n, k, experts, capacity, alignment, 0, 0, 0, 0, 0]
        routes = [rng.randrange(-1, experts) for _ in range(size)]
        payload = pack("q", routes)
        counts = [routes.count(e) for e in range(experts)]
        sizes = [(c + alignment - 1) // alignment * alignment for c in counts]
        ends = list(accumulate(sizes))
        starts = [0] + ends[:-1]
        pe, pt, pr = ([-1] * capacity for _ in range(3))
        inverse = [-1] * size
        # Single-block route order is reversed within each warp chunk.
        warps = 8 if experts <= 256 else 16 if experts <= 512 else 32
        chunk = (size + warps * 32 - 1) // (warps * 32) * 32
        for e, start in enumerate(starts):
            indices = sorted(
                (i for i, x in enumerate(routes) if x == e),
                key=lambda i: (i // chunk, -i),
            )
            for pos, i in enumerate(indices, start):
                pe[pos], pt[pos], pr[pos], inverse[i] = e, i // k, i, pos
        result = pack("i", pe + pt + pr + inverse + starts + ends + sizes)
    else:
        columns = extra[0] if extra else 0
        capacity = size + 3
        head = [3 if columns else 2, n, k, 0, capacity, 0, width, 1, columns, 0, 0]
        positions = list(range(size))
        x = bytes((i * 73 + 19) % 256 for i in range(n * width))
        sf = bytes((i * 37 + 11) % 256 for i in range(n * columns * 4))
        if seed != 42:
            rng.shuffle(positions)
            x, sf = rng.randbytes(len(x)), rng.randbytes(len(sf))
        payload = (
            x + pack("i", positions + [i % 3 for i in range(size)] + [-1] * 3) + sf
        )

        def scatter(data, stride):
            out = bytearray(capacity * stride)
            for i, p in enumerate(positions):
                start = i // k * stride
                out[p * stride : (p + 1) * stride] = data[start : start + stride]
            return out

        result = scatter(x, width) + scatter(sf, columns * 4)
    return pack("Q", [MAGIC, *head]) + payload, pack(
        "Q", [MAGIC, 0, head[0], len(result)]
    ) + result
