"""A run can be searched, promoted or published only through this gate."""

import hmac
import json
import tempfile
from dataclasses import asdict
from pathlib import Path
from subprocess import TimeoutExpired

from evaluation.benchmark import memory
from backends.registry import get_backend
from core.auditor import audit_disassembly, digest
from core.run_store import read, save
from core.target_loader import workload_target, dependencies
from evaluation.benchmark.suite import Suite, secret, sha, state


def receipt(root, phase):
    return state() / (sha(str(root.resolve())) + "." + phase)


def seal(root, phase, record):
    # Outside the candidate tree. A failed receipt cannot be replaced by a rerun.
    with receipt(root, phase).open("x") as out:
        json.dump(
            [record, hmac.digest(secret(), sha(record).encode(), "sha256").hex()], out
        )
    save(root / (phase + ".json"), record)


def trusted(root, phase):
    path = receipt(root, phase)
    if not path.exists():
        return None
    record, signature = read(path)
    if not hmac.compare_digest(
        signature, hmac.digest(secret(), sha(record).encode(), "sha256").hex()
    ):
        raise ValueError("invalid receipt")
    return record


def binding(root, row, suite):
    pack = workload_target(row["target_id"], row["workload_id"])
    manifest = read(root / "artifacts.json")
    tc = pack["toolchain"]
    required = {
        "build/" + tc["elf"],
        "kernel.dis",
        "target.json",
        "workload_spec.json",
        *("source/" + n for n in tc["source_files"]),
    }
    if (
        set(manifest) != required
        or any(digest(root / f) != v for f, v in manifest.items())
        or read(root / "target.json") != pack
        or read(root / "workload_spec.json") != suite.spec
        or read(root / "suite.json") != suite.manifest()
        or read(root / "summary.json") != row
        or root.name != row["run_id"]
        or row["suite_sha256"] != suite.fingerprint
        or any(
            digest(dependencies(pack) / tc["project"] / f) != h
            for f, h in tc["trusted_sha256"].items()
        )
        or digest(root / "perf/input.bin") != suite.inputs["perf_0"]
    ):
        raise ValueError("changed build, configuration or suite")
    objects = {
        f: digest(root / "build" / Path(f).with_suffix(".o"))
        for f in tc["source_files"]
    }
    return sha(
        [
            row,
            manifest,
            objects,
            suite.fingerprint,
            digest(Path(tc["simulators"]["cmodel"]["runner"]))
            if row["target_id"] == "ra_cmodel"
            else digest(dependencies(pack) / tc["simulators"]["gem5"]["config"]),
            digest(root / "metrics.json"),
            digest(root / "perf/output.bin"),
        ]
    )


def spot_ids(suite, prior, cycles, threshold=0.03):
    if (
        prior
        and min(r["performance"]["roi_cycles"] for r in prior) / cycles > 1 + threshold
    ):
        return suite.ids("boundary")[:2]
    return []


def run_cases(sim, elf, suite, keys, records, guard=False):
    root = elf.parent.parent
    for key in keys:
        group, spec, seed = suite.cases[key]
        private = group in ("holdout", "release")
        name = ("guard_" if guard else "") + key
        detail = dict(id=name, input_sha256=suite.inputs[key], passed=False)
        records.append(detail)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) if private else root / "checks" / name
                debug = (
                    [
                        "--debug-start=1",
                        "--debug-end=500000000",
                        "--debug-flags=MemoryAccess",
                        "--debug-file=access.log",
                    ]
                    if guard
                    else ()
                )
                result = sim._simulate(
                    elf, spec, folder, 60, atomic=True, seed=seed, debug=debug
                )
                if guard:
                    detail["access"] = (
                        "SPM input and canary integrity"
                        if sim.pack["target_id"] == "ra_cmodel"
                        else memory.check(folder, len(spec["roi"]))
                    )
                if digest(folder / "input.bin") != suite.inputs[key]:
                    raise ValueError("input changed")
                detail.update(
                    asdict(result) if not private else {"passed": result.passed}
                )
                if not result.passed:
                    raise RuntimeError("output mismatch")
        except Exception as exc:
            detail["reason"] = (
                "private differential failed" if private else str(exc)[-550:]
            )
            if isinstance(exc, (TimeoutExpired, OSError)):
                raise OSError(detail["reason"]) from None
            raise RuntimeError(f"{name}: {detail['reason']}") from None


def freeze_trial(root, row, suite, records):
    for key, folder in zip(
        ["fast_0", "fast_1", "perf_0"], ["functional", "challenge", "perf"]
    ):
        if digest(root / folder / "input.bin") != suite.inputs[key]:
            raise ValueError("unexpected fast or perf input")
        records.append(dict(id=key, passed=True, input_sha256=suite.inputs[key]))
    seal(
        root,
        "trial",
        dict(binding=binding(root, row, suite), checks=records, passed=True),
    )


def complete(checks, expected, suite):
    return (
        bool(expected)
        and len(checks) == len(expected)
        and sorted(c["id"] for c in checks) == sorted(expected)
        and all(
            c["passed"] is True
            and c["input_sha256"] == suite.inputs[c["id"].removeprefix("guard_")]
            for c in checks
        )
    )


def status(root, row):
    """Search eligibility, formal verdict and diagnostic. Missing evidence never promotes."""
    if row.get("status", "ok") != "ok" or not all(
        (row.get(k) or {}).get("pass") is True for k in ("audit", "correctness")
    ):
        return False, "failed", "preconditions"
    try:
        for phase in ("boundary", "acceptance", "release"):
            path = root / (phase + ".json")
            if path.exists() and read(path).get("error"):
                return False, "unverified", phase
            if path.exists() and read(path)["passed"] is False:
                return False, "failed", phase
            if phase != "boundary":
                evidence = trusted(root, phase)
                if (
                    evidence is None
                    and path.exists()
                    and (root / "trial.json").exists()
                ):
                    return False, "unverified", "missing trusted receipt"
                if evidence and evidence.get("error"):
                    return False, "unverified", phase
                if evidence and not evidence["passed"]:
                    return False, "failed", phase
        trial = trusted(root, "trial")
        if not trial:
            return False, "unverified", "no frozen trial"
        suite = Suite(row["workload_id"])
        token = binding(root, row, suite)
        if (
            trial["binding"] != token
            or read(root / "trial.json") != trial
            or not complete(
                trial["checks"],
                suite.ids("fast", "perf", "regression") + row["spot_checks"],
                suite,
            )
        ):
            return False, "unverified", "stale trial"
        if row.get("gate_status", "passed") != "passed":
            # The trial above is authentic and reproducible. It may be edited
            # again by explicit ID, but must never enter any best ranking.
            return False, "rejected", row["gate_status"]
        for phase in ("acceptance", "release"):
            proof = trusted(root, phase)
            if proof is None:
                if phase == "acceptance":
                    return True, "unverified", "pending acceptance"
                return True, "passed", "accepted"
            ids = suite.ids(
                "boundary",
                "regression",
                "holdout" if phase == "acceptance" else "release",
            )
            ids += ["guard_" + k for k in guard_ids(suite)]
            observed = read(root / (phase + ".json"))
            missing = set(ids) - {c["id"] for c in observed["checks"]}
            if missing:
                return False, "unverified", "missing: " + ",".join(sorted(missing))
            if (
                proof["binding"] != token
                or not complete(proof["checks"], ids, suite)
                or observed != proof
                or digest(root / "guard" / proof["elf"]) != proof["guard_sha256"]
            ):
                return False, "unverified", "incomplete or stale " + phase
        return True, "passed", "released"
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ) as exc:
        return False, "unverified", str(exc)[:160]


def guard_ids(suite):
    return ["fast_0", *suite.ids("regression"), suite.ids("boundary")[0]]


def validate(root, row, *, release=False):
    phase = "release" if release else "acceptance"
    search, verdict, reason = status(root, row)
    if not search or (release and verdict != "passed"):
        return False
    if trusted(root, phase):
        return verdict == "passed"
    suite = Suite(row["workload_id"])
    pack = read(root / "target.json")
    sim = get_backend(row["backend"], pack)
    elf = root / "build" / pack["toolchain"]["elf"]
    checks = []
    record = dict(
        binding=binding(root, row, suite),
        elf=elf.name,
        elf_sha256=digest(elf),
        passed=False,
        checks=checks,
        access_trace="unverified",
        guard_scope=guard_ids(suite),
    )
    try:
        audit_disassembly(root / "kernel.dis", pack["isa_manifest"])
        run_cases(
            sim,
            elf,
            suite,
            suite.ids("boundary")
            + suite.ids("regression")
            + ["release" if release else "holdout"],
            checks,
        )
        if release:
            # Repeat the uninstrumented timed ELF without touching the archived perf folder.
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                (base / "build").symlink_to(elf.parent)
                (base / "kernel.dis").symlink_to(root / "kernel.dis")
                measured = sim.run_perf(base / "build" / elf.name, suite.spec)
                cycles = sim.parse_summary_metrics(measured, pack).roi_cycles
                if (
                    cycles != row["performance"]["roi_cycles"]
                    or digest(base / "perf/input.bin") != suite.inputs["perf_0"]
                ):
                    raise ValueError("release timing or input differs")
                record["roi_cycles"] = cycles
        guarded = sim.guarded_elf(root)
        record["guard_sha256"] = digest(guarded)
        run_cases(sim, guarded, suite, guard_ids(suite), checks, True)
        if record["binding"] != binding(root, row, suite):
            raise ValueError("build changed during verification")
        record["access_trace"] = (
            "SPM final-state guards, no read trace"
            if row["target_id"] == "ra_cmodel"
            else "guarded buffers only"
        )
        record["passed"] = True
    except Exception as exc:
        record["error"] = isinstance(exc, (TimeoutExpired, OSError)) or not checks
        record["reason"] = str(exc)[-600:]
    seal(root, phase, record)
    return status(root, row)[1] == "passed"
