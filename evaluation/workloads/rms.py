"""Independent double precision reference on the actual encoded FP32 inputs."""

import math
import random
import struct

from backends.base import VerifyResult


def generate(spec, seed=42):
    (n,) = spec["shapes"]
    rng = random.Random(seed)
    mode = spec.get("distribution", "random")
    x = [rng.uniform(-4, 4) for _ in range(n)]
    if mode == "zero":
        x = [0.0] * n
    elif mode == "constant":
        x = [-3.0] * n
    elif mode == "mixed":
        x = [(-1.0) ** i * 10 ** ((i % 3 - 1) * 6) for i in range(n)]
    elif mode != "random":
        raise ValueError(mode)
    raw = struct.pack(f"<{2 * n}f", *x, *(rng.uniform(-2, 2) for _ in range(n)))
    data = struct.unpack(f"<{2 * n}f", raw)
    den = math.sqrt(math.fsum(v * v for v in data[:n]) / n + 1e-5)
    return struct.pack("<Q", n) + raw, [v / den * w for v, w in zip(data[:n], data[n:])]


def compare(raw, expected, tolerance):
    if len(raw) != 4 * len(expected):
        return VerifyResult(False, None, None, {"bytes": len(raw)})
    absolute = relative = 0.0
    for i, (v, ref) in enumerate(
        zip(struct.unpack(f"<{len(expected)}f", raw), expected)
    ):
        if not math.isfinite(v) or not math.isfinite(ref):
            return VerifyResult(False, None, None, {"nonfinite_at": i})
        err = abs(v - ref)
        absolute = max(absolute, err)
        relative = max(relative, err / max(abs(ref), 1e-30))
        if err > tolerance["atol"] + tolerance["rtol"] * abs(ref):
            return VerifyResult(
                False, absolute, relative, {"index": i, "value": v, "expected": ref}
            )
    return VerifyResult(True, absolute, relative)
