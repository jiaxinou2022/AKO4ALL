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
                ]
            ),
            "unsupported",
        )

    def _unsupported(self, *args, **kwargs):
        raise NotImplementedError("cmodel adapter has no configured executable")

    build = verify_functional = run_perf = _unsupported
    parse_summary_metrics = parse_detailed_trace = _unsupported
