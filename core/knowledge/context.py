"""Server-side retrieval policy. A task profile is never taken from a search filter."""

from dataclasses import dataclass
import re

import yaml

from core.target_loader import TARGETS, workload_target

BACKGROUND = re.compile(r"\b(dma|bank|tlb|ddr|cache|tcm|ppmu)\b", re.I)
NOTICE = "[BACKGROUND_ONLY: 当前受控 IR 接口暂不可直接改写此机制，仅用于解释硬件行为]"
MODES = {"common", "soc", "runtime"}
UNITS = {"scalar", "rvv", "ztt", "multicore", "memory", "dma", "ppmu"}
FIELDS = (
    "execution_modes",
    "required_units",
    "actionable_in_current_ir",
    "workload_aliases",
)


@dataclass(frozen=True)
class TaskRetrievalContext:
    target: str
    execution_mode: str
    available_units: frozenset[str]
    workload_name: str | None

    @classmethod
    def from_pack(cls, pack, workload):
        soc = pack["hardware_spec"].get("soc_profile")
        units = {"scalar", "memory"}
        if (
            workload != "ame_matmul"
            and "RVV-integer-subset" in pack["isa_manifest"]["extensions"]
        ):
            units.add("rvv")
        if soc:
            units.add("ppmu")
            if soc["prepacked"]:
                units.add("ztt")
            if soc["active_hart_limit"] > 1:
                units.add("multicore")
        return cls("cmodel", "soc" if soc else "runtime", frozenset(units), workload)

    @classmethod
    def unbound(cls, terms):
        """Legacy catalog queries use the configured mode, never a union across modes."""
        rows = yaml.safe_load((TARGETS / "ra_cmodel/cards.yaml").read_text())
        names = {r["workload"] for r in rows if "evidence" in r}
        hits = {
            r["workload"]
            for r in rows
            if "evidence" in r
            and any(
                a in terms or (not a.isascii() and a in terms[0])
                for a in r["workload_aliases"]
            )
        }
        if len(hits) == 1:
            name = hits.pop()
            return cls.from_pack(workload_target("ra_cmodel", name), name)
        catalog = [
            cls.from_pack(workload_target("ra_cmodel", name), name)
            for name in sorted(names)
        ]
        return cls(
            "cmodel",
            catalog[0].execution_mode,
            frozenset.union(*(c.available_units for c in catalog)),
            None,
        )

    def allows(self, row, query=""):
        return (
            (
                "common" in row["execution_modes"]
                or self.execution_mode in row["execution_modes"]
            )
            and self.available_units.issuperset(row["required_units"])
            and (row["actionable_in_current_ir"] or BACKGROUND.search(query or ""))
        )


def metadata(row):
    missing = set(FIELDS) - row.keys()
    if missing:
        raise ValueError(
            f"{row.get('id')}: missing retrieval metadata {sorted(missing)}"
        )
    return {key: row[key] for key in FIELDS}


def vector_op(name):
    return name.startswith("vector.") or name in (
        "llvm.extractelement",
        "llvm.insertelement",
    )
