"""Portable, strict records for the offline builders and the local search index."""

import re
from dataclasses import asdict, dataclass, field

from core.knowledge.context import MODES, UNITS, metadata

TARGETS = {"common", "gem5_minor", "cmodel", "unimplemented_archive"}
KINDS = {"hardware", "syntax", "pitfall", "recipe"}
SCOPES = {
    "compiler_lowering",
    "isa_semantics",
    "hw_microarch",
    "memory_hierarchy",
    "sync_and_state",
    "gem5_minor_only",
    "cmodel_only",
}
VERIFIERS = {"buddy-opt", "trace_verified", "doc_unverified"}


def count_tokens(text):
    """Deterministic offline size proxy, not a particular LLM's tokenizer."""
    return len(re.findall(r"[\u3400-\u9fff]|[a-zA-Z_]+|\d+|[^\s]", text))


@dataclass
class Card:
    id: str
    kind: str
    target: str
    scope: str
    dialects: list[str]
    isa_exts: list[str]
    ops: list[str]
    aliases: list[str]
    title: str
    body: str
    wrong_right_snippet: str
    source_ref: str
    verified_by: str
    parent_id: str | None = None
    details: dict[str, str] = field(default_factory=dict)

    execution_modes: list[str] = field(default_factory=lambda: ["common"])
    required_units: list[str] = field(default_factory=list)
    actionable_in_current_ir: bool = True
    workload_aliases: list[str] = field(default_factory=list)

    def __post_init__(self):
        for key, allowed in (
            ("kind", KINDS),
            ("target", TARGETS),
            ("scope", SCOPES),
            ("verified_by", VERIFIERS),
        ):
            if getattr(self, key) not in allowed:
                raise ValueError(f"invalid {key} on {self.id}")
        for value in (self.id, self.title, self.body, self.source_ref):
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise ValueError(f"invalid required string on {self.id}")
        for group in (
            self.dialects,
            self.isa_exts,
            self.ops,
            self.aliases,
            self.execution_modes,
            self.required_units,
            self.workload_aliases,
        ):
            if not isinstance(group, list) or not all(
                isinstance(s, str) and s.strip() for s in group
            ):
                raise ValueError(f"invalid list on {self.id}")
        if (
            not self.execution_modes
            or not set(self.execution_modes) <= MODES
            or not set(self.required_units) <= UNITS
            or type(self.actionable_in_current_ir) is not bool
        ):
            raise ValueError(f"invalid retrieval metadata on {self.id}")
        if not isinstance(self.wrong_right_snippet, str) or (
            self.parent_id is not None
            and (not isinstance(self.parent_id, str) or not self.parent_id.strip())
        ):
            raise ValueError(f"invalid snippet or parent on {self.id}")
        if not isinstance(self.details, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in self.details.items()
        ):
            raise ValueError(f"invalid details on {self.id}")
        if self.scope in (
            "cmodel_only",
            "gem5_minor_only",
        ) and self.target != self.scope.removesuffix("_only"):
            raise ValueError(f"inconsistent scope on {self.id}")

    @classmethod
    def from_dict(cls, row):
        if isinstance(row, dict) and row.get("target") != "unimplemented_archive":
            metadata(row)
        try:
            return cls(**row)
        except TypeError as exc:
            raise ValueError(f"invalid card: {exc}") from exc

    def to_dict(self):
        row = asdict(self)
        if self.target == "unimplemented_archive":
            for key in metadata(row):
                row.pop(key)
        return row

    @property
    def search_text(self):
        return " ".join(
            " ".join(
                [
                    self.id,
                    self.title,
                    *self.ops,
                    *self.aliases,
                    *self.isa_exts,
                    *self.dialects,
                    self.body,
                    self.wrong_right_snippet,
                    *self.details.values(),
                ]
            ).split()
        )


@dataclass
class OpEntry:
    op_name: str
    dialect: str
    assembly_format: str
    operand_constraints: list[str]
    result_constraints: list[str]
    minimal_examples: list[dict]

    def __post_init__(self):
        if self.dialect != self.op_name.split(".")[0] or not self.assembly_format:
            raise ValueError(self.op_name)
        for ex in self.minimal_examples:
            if ex["verified"] is not True or not ex["source_ref"] or not ex["code"]:
                raise ValueError(f"unverified {self.op_name}")
