"""Shape decisions are independent of compiler and simulator availability."""

import pytest

from evaluation.benchmark.buckets import assess, config
from evaluation.benchmark.suite import Suite


def measure(
    primary=1000,
    short=100,
    *,
    parent=None,
    baseline=None,
    best=None,
    policy="on_primary_competitive",
):
    cfg = dict(config(Suite("expand_tail"), "cmodel"), run_policy=policy)

    def sample(b):
        return dict(steps={"primary": primary, "short_16_31": short}.get(b["id"], 200))

    return assess(cfg, sample, parent, baseline or parent, best or parent)


def test_baseline_noise_and_pass():
    base = measure()
    assert len(base["shape_buckets"]) == 5
    for delta in (0, 3, 9):
        r = measure(800, 100 + delta, parent=base)
        assert r["promoted_to_best"] and r["gate_status"] == "passed"
        assert r["shape_buckets"]["short_16_31"]["vs_best_steps"] == delta
    assert not measure(1000, parent=base)["promoted_to_best"]


@pytest.mark.parametrize(
    "parent,current,reference", [(1000, 1060, "parent"), (1070, 1090, "baseline")]
)
def test_double_lock(parent, current, reference):
    base = measure(short=1000)
    r = measure(700, current, parent=measure(900, parent), baseline=base, best=base)
    assert not r["promoted_to_best"] and r["gate_status"] == "rejected_by_guard_bucket"
    d = r["diagnostic"]
    assert d["kind"] == "shape_bucket_regression" and "rvv_short" in d["injected_cards"]
    assert len(d["regressed_buckets"]) == 1
    b = d["regressed_buckets"][0]
    assert b["bucket"] == "short_16_31" and b["violations"][0]["reference"] == reference
    assert b["vs_parent_steps"] == current - parent
    assert d["primary_summary"]["steps"] == 700 and "24 B" in d["next_action"]


def test_exact_threshold_and_skip():
    base = measure(short=1000)
    assert measure(900, 1050, parent=base)["promoted_to_best"]
    assert not measure(900, 110, parent=measure())["promoted_to_best"]
    skipped = measure(1300, 1000, parent=base)
    assert len(skipped["shape_buckets"]) == 1 and not skipped["promoted_to_best"]
    assert skipped["gate_status"] == "rejected_by_primary"
    assert len(measure(1300, 1000, parent=base, policy="always")["shape_buckets"]) == 5
    assert (
        len(
            measure(900, 1000, parent=measure(700, 1000), baseline=base)[
                "shape_buckets"
            ]
        )
        == 5
    )


def test_no_plan():
    assert config(Suite("ame_matmul"), "cmodel") is None
    assert config(Suite("expand_tail"), "gem5") is None
    assert assess(None, lambda _: pytest.fail("unexpected timing")) == {}
