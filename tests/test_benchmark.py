import json
import struct
from types import SimpleNamespace

import pytest

from core.auditor import digest
from core.run_store import eligible, read, save, task_dir
from evaluation.benchmark import gate, memory
from evaluation.benchmark.providers import mapping_sample
from evaluation.benchmark.publish import aggregate
from evaluation.benchmark.suite import Suite, load, public_catalog
from evaluation.workloads import rms
from interfaces.service import restore_run


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("AKO_EVIDENCE_DIR", str(tmp_path / "receipts"))
    monkeypatch.setenv("AKO_RUNS", str(tmp_path / "runs"))


def test_frozen():
    assert not any(
        k in json.dumps(public_catalog())
        for k in ("holdout", "seed", "private", "release")
    )
    s = Suite("mapping_small")
    assert s.ids("boundary")[0] == "experts_33_balanced"
    assert len(s.ids("boundary")) == 24
    assert s.inputs["holdout"] != s.inputs["release"]
    assert s.inputs["fast_0"] == s.inputs["perf_0"]
    assert s.inputs["original_e33"].startswith("4f2f5fb02cf0")
    assert Suite("mapping_small").fingerprint == s.fingerprint
    for k in ("expand_tail", "sf_row", "rmsnorm"):
        assert Suite(k).ids("boundary")


@pytest.mark.parametrize(
    "kind", ["empty", "adapter", "duplicate", "comparator", "history", "domain"]
)
def test_bad_plan(kind):
    p = load("mapping_small")
    b = p["suites"]["boundary"]
    if kind == "empty":
        b["values"] = []
    elif kind == "duplicate":
        b["distributions"].append("balanced")
    elif kind == "history":
        p["suites"]["regression"].pop()
    elif kind == "adapter":
        p["input"]["adapter"] = "some_module:load"
    elif kind == "domain":
        p["rules"]["domain"]["experts"] = [1, 4]
    else:
        p["compare"] = None
    with pytest.raises(ValueError):
        Suite("mapping_small", p)


def test_fp32():
    tol = Suite("rmsnorm").spec["tolerance"]
    assert rms.compare(struct.pack("<f", 1.000001), [1.0], tol).passed
    for v in (float("nan"), float("inf"), 1.01):
        assert not rms.compare(struct.pack("<f", v), [1.0], tol).passed
    assert not rms.compare(b"", [1.0], tol).passed
    data, expected = rms.generate(dict(shapes=[1], distribution="constant"))
    _, x, w = struct.unpack("<Qff", data)
    assert x == -3 and expected[0] == pytest.approx(-3 * w / (9 + 1e-5) ** 0.5)


def test_spot_fail_fast(tmp_path):
    suite = Suite("expand_tail")
    assert not gate.spot_ids(suite, [{"performance": {"roi_cycles": 103}}], 100)
    keys = gate.spot_ids(suite, [{"performance": {"roi_cycles": 104}}], 100)
    assert len(keys) == 2

    def broken(*args, **kwargs):
        raise RuntimeError("protected buffer")

    checks = []
    with pytest.raises(RuntimeError, match="protected buffer"):
        gate.run_cases(
            SimpleNamespace(_simulate=broken), tmp_path / "build/a", suite, keys, checks
        )
    assert len(checks) == 1 and not checks[0]["passed"]


def test_access_ranges(tmp_path):
    (tmp_path / "gem5.log").write_text("STAMP 16\nSTACK 128 256\nBUFFER 32 8 1\n")

    def request(op, addr):
        return f"1: global: {op} from cpu.data of size 4 on address {addr:#x}\n"

    mark = request("Write", 16)
    for op, addr in [("Read", 37), ("Write", 32), ("Read", 40)]:
        (tmp_path / "access.log").write_text(mark + request(op, addr) + mark)
        with pytest.raises(ValueError, match=f"{addr:#x}"):
            memory.check(tmp_path, 1)
    (tmp_path / "access.log").write_text(mark + request("Read", 36) + mark)
    assert memory.check(tmp_path, 1)["buffer_requests"] == 1


def test_aggregate():
    row = dict(
        workload="a",
        source="joint",
        input={"origin": "synthetic"},
        target="ame",
        backend="gem5",
        baseline=100,
        cycles=50,
    )
    slower = dict(row, workload="b", cycles=103)
    result = aggregate([row, slower])["synthetic"]
    assert result["geomean"] > 1 and not result["passed"]
    assert aggregate([row, dict(slower, cycles=102)])["synthetic"]["passed"]
    assert len(aggregate([row, dict(slower, input={"origin": "real_trace_raw"})])) == 2
    with pytest.raises(ValueError):
        aggregate([row, dict(slower, source="other")])


def test_sliced_adapter(tmp_path):
    sample = tmp_path / "test.json"
    save(
        sample,
        dict(version=1, tokens=4, experts=3, topk=1, expert_ids=[[1], [0], [1], [0]]),
    )
    src = dict(
        adapter="moe_mapping_v1",
        sample_id="test",
        origin="real_trace_sliced",
        sha256=digest(sample),
        version=1,
        slice_policy=dict(method="token_indices", indices=[0, 1], max_tv=0),
    )
    base = dict(tokens=2, experts=3, topk=1)
    assert mapping_sample(src, base, tmp_path) == {"routes": [1, 0]}
    src["slice_policy"]["indices"] = [0, 2]
    with pytest.raises(ValueError):
        mapping_sample(src, base, tmp_path)


def test_signed_promotion_and_rollback(monkeypatch, tmp_path):
    suite = Suite("mapping_small")
    monkeypatch.setattr(gate, "binding", lambda root, *_: digest(root / "elf"))

    def trial(name, cycles):
        root = task_dir("t") / name
        root.mkdir(parents=True)
        (root / "elf").write_text(name)
        row = dict(
            run_id=name,
            workload_id="mapping_small",
            status="ok",
            audit={"pass": True},
            correctness={"pass": True},
            performance={"roi_cycles": cycles},
            spot_checks=[],
        )
        save(root / "summary.json", row)

        def checks(ids):
            return [
                dict(
                    id=k,
                    passed=True,
                    input_sha256=suite.inputs[k.removeprefix("guard_")],
                )
                for k in ids
            ]

        gate.seal(
            root,
            "trial",
            dict(
                binding=digest(root / "elf"),
                passed=True,
                checks=checks(suite.ids("fast", "regression", "perf")),
            ),
        )
        (root / "guard").mkdir()
        (root / "guard/elf").touch()
        proof = dict(
            binding=digest(root / "elf"),
            passed=True,
            elf="elf",
            guard_sha256=digest(root / "guard/elf"),
            checks=checks(
                suite.ids("regression", "boundary", "holdout")
                + ["guard_" + k for k in gate.guard_ids(suite)]
            ),
        )
        return root, row, proof

    fast, fr, fproof = trial("fast", 50)
    slow, sr, proof = trial("slow", 100)
    assert not list(eligible("t", True))
    assert (
        restore_run("t", "accepted_best", str(tmp_path / "unused"))["status"] == "error"
    )
    gate.seal(slow, "acceptance", proof)
    assert list(eligible("t", True)) == [sr]
    assert len(list(eligible("t"))) == 2
    gate.seal(fast, "acceptance", dict(fproof, passed=False))
    (fast / "acceptance.json").unlink()
    assert gate.status(fast, fr)[1] == "failed"
    assert list(eligible("t")) == [sr]
    path = slow / "acceptance.json"
    altered = read(path)
    altered["checks"][1] = altered["checks"][0]
    save(path, altered)
    assert "original_e33" in gate.status(slow, sr)[2]
    assert not list(eligible("t", True))
    save(path, proof)
    (slow / "elf").write_text("different")
    assert gate.status(slow, sr)[1] == "unverified"
