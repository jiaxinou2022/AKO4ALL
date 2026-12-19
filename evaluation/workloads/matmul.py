"""B independent 4x4 signed i32 tiles multiplied by one shared 4x4 weight."""

import random
import struct


def generate(spec, seed):
    (tiles,) = spec["shapes"]
    rng = random.Random(seed)
    data = [rng.randint(-16, 16) for _ in range(16 * (tiles + 1))]
    if spec.get("distribution") == "diagonal":
        data[-16:] = [rng.choice([-3, 2]) if i % 5 == 0 else 0 for i in range(16)]
    output = [
        sum(data[i + k] * data[-16 + 4 * k + j] for k in range(4))
        for i in range(0, tiles * 16, 4)
        for j in range(4)
    ]
    return (
        struct.pack(f"<Q{len(data)}i", tiles, *data),
        struct.pack(f"<{len(output)}i", *output),
    )
