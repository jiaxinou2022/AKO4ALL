"""Offline, digest-pinned expert-ID rows. The catalog is never executable."""

import json
from collections import Counter
from core.auditor import digest
from core.target_loader import ROOT, identifier


def mapping_sample(src, base, folder=None):
    if src["origin"] == "synthetic":
        if src["slice_policy"] is not None:
            raise ValueError("slice requires real trace")
        return {}
    if src["adapter"] != "moe_mapping_v1":
        raise ValueError("trace ABI not registered")
    path = (folder or ROOT / "evaluation/samples") / (
        identifier(src["sample_id"]) + ".json"
    )
    if path.is_symlink() or digest(path) != src["sha256"]:
        raise ValueError("unexpected trace digest")
    sample = json.loads(path.read_text())
    if (
        sample["version"] != src["version"]
        or sample["experts"] != base["experts"]
        or sample["topk"] != base["topk"]
    ):
        raise ValueError("trace metadata differs")
    policy = src["slice_policy"]
    if src["origin"] == "metadata_driven_synthetic":
        if sample["tokens"] != base["tokens"] or policy is not None:
            raise ValueError("metadata mismatch")
        return {}
    rows = sample["expert_ids"]
    if (
        not rows
        or len(rows) != sample["tokens"]
        or any(
            len(r) != base["topk"]
            or any(type(e) is not int or not -1 <= e < base["experts"] for e in r)
            for r in rows
        )
    ):
        raise ValueError("invalid expert IDs")
    if src["origin"] == "real_trace_sliced":
        if not policy or policy["method"] != "token_indices":
            raise ValueError("missing slice policy")
        ids = policy["indices"]
        if (
            not ids
            or len(set(ids)) != len(ids)
            or any(type(i) is not int or not 0 <= i < len(rows) for i in ids)
        ):
            raise ValueError("bad slice indices")
        subset = [rows[i] for i in ids]
        total, part = (Counter(e for r in a for e in r) for a in (rows, subset))
        drift = sum(
            abs(total[e] / len(rows) - part[e] / len(subset)) for e in total
        ) / (2 * base["topk"])
        if set(total) != set(part) or not 0 <= drift <= policy["max_tv"] <= 1:
            raise ValueError("slice violates histogram or empty expert policy")
        rows = subset
    elif src["origin"] != "real_trace_raw" or policy is not None:
        raise ValueError("unexpected trace source")
    if len(rows) != base["tokens"]:
        raise ValueError("incompatible sample size")
    return {"routes": [e for r in rows for e in r]}
