"""Bounded guard traces for workloads with expensive input snapshots."""

from backends.gem5.backend import Gem5Backend


class LongTraceGem5(Gem5Backend):
    def _simulate(self, elf, spec, where, timeout, atomic=False, debug=(), seed=42):
        if atomic and "--debug-flags=MemoryAccess" in debug:
            limit = int(self.config["guard_trace_end_tick"])
            debug = [
                f"--debug-end={limit}" if arg.startswith("--debug-end=") else arg
                for arg in debug
            ]
        return super()._simulate(elf, spec, where, timeout, atomic, debug, seed)
