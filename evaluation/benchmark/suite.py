"""Trusted suite registry. Only public() is safe for the optimization agent."""

import hashlib
import json
import math
import os
import secrets
from pathlib import Path

import yaml

from core.auditor import digest
from core.target_loader import ROOT, identifier, load_workload
from evaluation.workloads import matmul, moe, rms
from evaluation.benchmark.providers import mapping_sample

REGISTRY = {
    "ame_matmul_v1": (matmul, "matmul_oracle_v1", "exact_all_defined_bytes", ["tiles"]),
    "moe_mapping_v1": (
        moe,
        "mapping_oracle_v1",
        "exact_all_defined_bytes",
        ["tokens", "topk", "experts", "alignment"],
    ),
    "moe_expand_v1": (
        moe,
        "moe_expand_oracle_v1",
        "exact_all_defined_bytes",
        ["tokens", "topk", "width"],
    ),
    "rmsnorm_v1": (rms, "rmsnorm_oracle_v1", "fp32", ["length"]),
}


def sha(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def state():
    path = Path(
        os.getenv("AKO_EVIDENCE_DIR", Path.home() / ".local/state/ako-sim")
    ).resolve()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def secret():
    key = state() / "key"
    if not key.exists():
        try:
            with key.open("xb") as stream:
                stream.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    value = key.read_bytes()
    if len(value) != 32:
        raise ValueError("invalid verifier key")
    return value


def public(plan):
    return dict(
        operator=plan["operator"],
        contract=plan["contract"],
        rules=plan["rules"],
        invariants=plan["checks"],
        boundary_axes=[plan["suites"]["boundary"]["axis"]],
    )


def load(name):
    path = ROOT / "evaluation/workloads" / identifier(name) / "suite.yaml"
    return yaml.safe_load(path.read_text())


def public_catalog():
    return {
        p.parent.name: public(load(p.parent.name))
        for p in sorted((ROOT / "evaluation/workloads").glob("*/suite.yaml"))
    }


class Suite:
    def __init__(self, name, plan=None):
        self.plan = p = load(name) if plan is None else plan
        self.spec = spec = load_workload(name)
        rules = p["rules"]
        src = p["input"]
        adapter = src["adapter"]
        if adapter not in REGISTRY:
            raise ValueError("unregistered input provider")
        sample = mapping_sample(src, p["base"])
        spec.update(sample)
        if not src["version"] or not src["conversion_version"] or not p["operator"]:
            raise ValueError("missing provenance")
        module, oracle, compare, axes = REGISTRY[adapter]
        if spec["roi"] == ["expand", "sf"]:
            axes = axes + ["columns"]
        if (
            p["schema"] != 1
            or p["workload"] != name
            or p["roi"] != spec["roi"]
            or p["contract"] != adapter
            or p["reference"] != oracle
            or p["compare"] != compare
            or spec["golden_ref"] != module.__name__ + ":generate"
            or rules["dtype"] != spec["dtype"]
            or rules["in_place_buffers"]
            or rules["alias"] != "disjoint"
            or rules["layout"] != "contiguous row-major"
            or rules["stride"] != "dense"
            or rules["multi_output_rules"]["atomic_reduction"]
            or not {"input_unchanged", "bounds", "oracle"} <= set(p["checks"])
            or not rules["read_only"]
            or not rules["multi_output_rules"]["joint"]
            or not all(p["source_ref"].get(k) for k in ("source", "path", "symbol"))
            or set(p["base"]) != set(axes)
            or [p["base"][k] for k in axes] != spec["shapes"]
        ):
            raise ValueError("incompatible contract, reference or ABI")
        if compare == "fp32" and not all(
            isinstance(spec["tolerance"], dict)
            and math.isfinite(spec["tolerance"][k])
            and spec["tolerance"][k] >= 0
            for k in ("atol", "rtol")
        ):
            raise ValueError("missing finite tolerance")
        self.cases = {}
        self.inputs = {}
        self.excluded = []
        suites = p["suites"]
        b = suites["boundary"]
        axis = b["axis"]
        if (
            axis not in axes
            or not b["values"]
            or not b["distributions"]
            or sorted(b["values"]) != sorted(b["priority_order"])
            or suites["fast"] != [{"seed": 42}, {"seed": 73}]
            or suites["perf"] != [{"seed": 42}]
            or not suites["regression"]
            or any(not item["sha256"] for item in suites["regression"])
            or (
                name == "mapping_small"
                and not {("original_e17", 17, 113), ("original_e33", 33, 113)}
                <= {(i["id"], i["experts"], i["seed"]) for i in suites["regression"]}
            )
            or not suites["holdout"]["manifest"]
        ):
            raise ValueError("empty or unsupported suite")

        def add(key, group, seed, distribution="random", overrides=None, pinned=None):
            identifier(key)
            if key.startswith("guard_") or key in self.cases or type(seed) is not int:
                raise ValueError("duplicate ID or invalid seed")
            values = dict(p["base"], **(overrides or {}))
            for k, v in values.items():
                lo, hi = rules["domain"][k]
                if type(v) is not int or not lo <= v <= hi:
                    if group == "boundary":
                        self.excluded.append(dict(id=key, reason=f"{k} outside domain"))
                        return
                    raise ValueError("invalid dimension")
            if distribution == "empty_expert" and values["experts"] < 2:
                self.excluded.append(dict(id=key, reason="needs at least two experts"))
                return
            case = dict(
                spec, shapes=[values[k] for k in axes], distribution=distribution
            )
            if group not in ("fast", "perf") or seed != 42:
                case.pop("routes", None)
            data = module.generate(case, seed)[0]
            h = hashlib.sha256(data).hexdigest()
            if pinned and h != pinned:
                raise ValueError("historical input changed")
            self.cases[key] = (group, case, seed)
            self.inputs[key] = h

        for group in ("fast", "perf", "regression"):
            for i, item in enumerate(suites[group]):
                add(
                    item.get("id", f"{group}_{i}"),
                    group,
                    item["seed"],
                    overrides={k: item[k] for k in axes if k in item},
                    pinned=item["sha256"] if group == "regression" else None,
                )
        for v in b["priority_order"]:
            for mode in b["distributions"]:
                add(f"{axis}_{v}_{mode}", "boundary", 113, mode, {axis: v})
        if not self.ids("boundary"):
            raise ValueError("no legal boundary")
        for phase in ("holdout", "release"):
            label = suites["holdout"]["manifest"] + ":" + phase
            seed = int.from_bytes(
                hashlib.blake2b(label.encode(), key=secret(), digest_size=8).digest(),
                "big",
            )
            add(phase, phase, seed)
        self.fingerprint = sha(
            [
                p,
                spec,
                self.inputs,
                digest(Path(module.__file__)),
                digest(Path(__file__)),
                digest(ROOT / "evaluation/benchmark/providers.py"),
                digest(ROOT / "evaluation/benchmark/gate.py"),
                digest(ROOT / "evaluation/benchmark/memory.py"),
                digest(ROOT / "backends/gem5/guard.inc"),
                digest(ROOT / "backends/gem5/special.sh"),
                digest(ROOT / "backends/gem5/codegen.py"),
                digest(ROOT / "backends/gem5/backend.py"),
                digest(ROOT / "backends/gem5/probe.inc"),
                digest(ROOT / "backends/gem5/ako_config.py"),
                digest(ROOT / "backends/gem5/aligned.ld"),
                digest(ROOT / "evaluation/workloads" / name / "main.c")
                if module in (rms, matmul)
                else None,
            ]
        )

    def ids(self, *groups):
        return [k for k, (g, _, _) in self.cases.items() if g in groups]

    def manifest(self):
        return dict(
            fingerprint=self.fingerprint,
            source_ref=self.plan["source_ref"],
            input=self.plan["input"],
            excluded=self.excluded,
            cases=[
                dict(
                    id=k,
                    group=g,
                    origin=self.plan["input"]["origin"]
                    if k in ("fast_0", "perf_0")
                    else "synthetic",
                    seed=s if g not in ("holdout", "release") else None,
                    input_sha256=self.inputs[k],
                )
                for k, (g, _, s) in self.cases.items()
            ],
        )
