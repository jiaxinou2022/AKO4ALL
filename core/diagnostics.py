"""Translate tool evidence into scoped guidance, never into an acceptance decision."""

import json
import re

import yaml

from core.target_loader import TARGETS, read_doc
from core import run_store
from evaluation.ame_codegen_probe import diagnose


def cards(*ids, backend="gem5"):
    rows = yaml.safe_load((TARGETS / "ame_current/cards.yaml").read_text())
    return [
        row
        for name in ids
        for row in rows
        if row["id"] == name
        and (backend == "gem5" or row["scope"] == "compiler_lowering")
    ]


def path_note(workload, spec):
    if workload == "expand_tail" and spec["shapes"][2] < 64:
        return f"{spec['shapes'][2]} B row. Whole kernel statically audited. 64 B loop trips = 0. Static copies do not predict dynamic savings."


def transfer(finding, stage, error, parent, pc=None, note=None):
    c = finding["static_counts"]
    refs = finding["advisory_source_refs"]
    if any(r["reason"] == "shared_tied_dest_state" for r in refs):
        card = "card_xame_shared_dest"
    elif finding["function"] == "ame_matmul":
        card = "card_xame_hoist_split"
    else:
        card = "card_xame_loop_chain"
    diagnostic = dict(
        kind="ame_register_transfer",
        failed_stage=stage,
        function=finding["function"],
        raw_error=error,
        parent_run_id=parent,
        asm_evidence=dict(
            pc=pc,
            restricted_ops=finding["disallowed"],
            store_load_pairs=min(c["mss.1r"], c["mls.1r"]),
            mss_1r=c["mss.1r"],
            mls_1r=c["mls.1r"],
        ),
        advisory_source_refs=refs,
        consecutive_hits=1,
        next_action=finding["quick_fix_hint"],
        reverify_target="store_load_pairs == 0",
        injected_cards=cards(card),
    )
    if note and finding["function"] == "ame_expand_generic":
        diagnostic["path_note"] = note
        diagnostic["injected_cards"] += cards("card_static_audit_zero_trip")
    return diagnostic


def archived_transfer(root, summary):
    """Require a real assertion or a matching rejected PC, then inspect post-RA asm."""
    reason = summary.get("reason", "")
    pc = None
    stem = symbol = None
    if summary.get("failed_stage") == "audit":
        violation = re.search(r"disallowed instruction at ([\da-f]+): (\S+)", reason)
        if not violation or not (root / "kernel.dis").exists():
            return
        pc = "0x" + violation[1]
        for line in (root / "kernel.dis").read_text().splitlines():
            header = re.match(r"^[\da-f]+ <([^>]+)>:", line)
            if header:
                symbol = header[1]
            if re.match(
                rf"^\s*{violation[1]}:\s+[\da-f]+\s+{re.escape(violation[2])}\s", line
            ):
                break
        else:
            return
        stage = "disasm_audit"
    elif summary.get("failed_stage") == "build" and (root / "compile.log").exists():
        log = (root / "compile.log").read_text(errors="replace")
        match = re.search(r"AssertionError: (\w+)", log)
        if not match or "check_codegen.py" not in log or "mss.1r" not in log:
            return
        stem = match[1]
        stage = "build_assert"
    else:
        return
    if not (root / "target.json").exists():
        return
    pack = run_store.read(root / "target.json")
    for asm in sorted((root / "build").glob("*.s")):
        if stem and asm.stem != stem:
            continue
        src = root / "source" / asm.with_suffix(".mlir").name
        if not src.exists():
            continue
        for f in diagnose(src.read_text(), asm.read_text(), pack["isa_manifest"]):
            if pc and (f["function"] != symbol or violation[2] not in f["disallowed"]):
                continue
            spec = root / "workload_spec.json"
            note = (
                path_note(summary.get("workload_id"), run_store.read(spec))
                if spec.exists()
                else None
            )
            return transfer(f, stage, reason, summary.get("parent_run_id"), pc, note)


def streak(task, diagnostic, hashes):
    # Count a warning followed by eval of the same source as one edit.
    history = run_store.task_dir(task) / "trajectory.jsonl"
    if not history.exists():
        return
    current = hashes
    for line in reversed(history.read_text().splitlines()):
        row = json.loads(line)
        kind = run_store.attempt(row, history.parent)
        if not kind or kind == "rejected":
            continue
        if kind not in ("codegen_warning", "ame_register_transfer"):
            break
        d = row.get("diagnostic") or {}
        if d.get("function") != diagnostic["function"]:
            break
        old = row.get("source_sha256") or {}
        common = old.keys() & current.keys()
        if not common or any(current[k] != old[k] for k in common):
            diagnostic["consecutive_hits"] += 1
        current = old
    if diagnostic["consecutive_hits"] >= 2:
        diagnostic["next_action"] = (
            "Restore the last passing parent. Change only one matrix state per attempt. Run Gate 2 first. Require store_load_pairs == 0 before eval."
        )


def source_error(error, parent):
    injected = []
    if "inttoptr" in error:
        snippet = (
            read_doc("ame_current", "mlir_idioms").split("<!-- GEP -->")[1].strip()
        )
        injected = [dict(id="gep", scope="compiler_lowering", rule=snippet)]
    return dict(
        kind="source_audit",
        failed_stage="audit_source",
        raw_error=error,
        parent_run_id=parent,
        injected_cards=injected,
    )


def failure(root, summary):
    stage = summary["failed_stage"]
    parent = summary.get("parent_run_id")
    reason = summary.get("reason", "")
    if stage == "precheck":
        return dict(
            kind="mlir_syntax",
            failed_stage=stage,
            raw_error=reason,
            parent_run_id=parent,
            injected_cards=[],
        )
    if stage == "audit_source":
        return source_error(reason, parent)
    if stage in ("functional", "spot_check"):
        return dict(
            kind="functional_mismatch",
            failed_stage=stage,
            parent_run_id=parent,
            raw_error=reason or str(summary.get("correctness"))[:450],
            injected_cards=cards("card_unroll_single_factor")
            if summary["workload_id"] == "ame_matmul"
            and summary.get("target_id") != "ra_cmodel"
            else [],
        )
    if stage in ("build", "audit"):
        return archived_transfer(root, summary)
