from backends.base import BackendCapabilities, SimulatorBackend


class CModelBackend(SimulatorBackend):
    def capabilities(self):
        return BackendCapabilities(
            [],
            [],
            dict.fromkeys(
                [
                    "roi_cycles",
                    "instructions",
                    "memory_bytes",
                    "active_cycles",
                    "overlap_cycles",
                    "isa_mix",
                    "stalls",
                    "fetch_starved_cycles",
                    "mem_wait_cycles",
                    "ame_busy_cycles",
                    "dep_stall_cycles",
                    "ame_overlap_cycles",
                ]
            ),
            "unsupported",
        )

    def _unsupported(self, *args, **kwargs):
        raise NotImplementedError("cmodel adapter has no configured executable")

    build = verify_functional = run_perf = _unsupported
    parse_summary_metrics = parse_detailed_trace = _unsupported
