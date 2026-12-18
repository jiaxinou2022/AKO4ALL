from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class BackendCapabilities:
    trace_levels: list[str]
    profile_actions: list[str]
    available_metrics: dict[str, bool | None]
    functional_path: str


@dataclass
class BuildResult:
    elf_path: Path
    disassembly: Path


@dataclass
class VerifyResult:
    passed: bool
    max_abs_err: int | float | None
    max_rel_err: float | None
    first_error: dict | None = None


@dataclass
class SimRunResult:
    directory: Path
    wall_seconds: float


@dataclass
class CanonicalMetrics:
    roi_cycles: int
    instructions: int
    memory_bytes: int | None = None
    active_cycles: dict = field(default_factory=dict)
    overlap_cycles: int | None = None
    isa_mix: dict = field(default_factory=dict)
    memory: dict = field(default_factory=dict)
    stalls: dict | None = None
    ifetch_bytes: int | None = None
    data_read_bytes: int | None = None
    data_write_bytes: int | None = None
    total_dram_bytes: int | None = None
    ifetch_share: float | None = None
    committed_insts: int | None = None
    inst_counts: dict = field(default_factory=dict)
    traffic_breakdown: dict = field(default_factory=dict)


class SimulatorBackend(ABC):
    def __init__(self, pack):
        self.pack = pack

    @abstractmethod
    def capabilities(self) -> BackendCapabilities: ...

    @abstractmethod
    def build(self, source_path, target_pack, out_dir) -> BuildResult: ...

    @abstractmethod
    def verify_functional(self, elf_path, workload_spec) -> VerifyResult: ...

    @abstractmethod
    def run_perf(
        self, elf_path, workload_spec, trace_level="summary", timeout_s=120
    ) -> SimRunResult: ...

    @abstractmethod
    def parse_summary_metrics(self, run_artifacts, target_pack) -> CanonicalMetrics: ...

    @abstractmethod
    def parse_detailed_trace(self, run_artifacts, query_req, target_pack) -> dict: ...
