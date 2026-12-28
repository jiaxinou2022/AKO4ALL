from backends.cmodel.backend import CModelBackend
from backends.gem5.backend import Gem5Backend

from backends.gem5.long_trace import LongTraceGem5
from backends.gem5.legacy import LegacyBenchmark

BACKENDS = {"legacy": LegacyBenchmark, "gem5": Gem5Backend, "cmodel": CModelBackend}


def get_backend(name, pack):
    if name not in BACKENDS:
        raise ValueError(f"unknown backend {name}")
    if (
        name == "gem5"
        and "guard_trace_end_tick" in pack["toolchain"]["simulators"][name]
    ):
        return LongTraceGem5(pack)
    if name == "cmodel" and pack.get("hardware_spec", {}).get("soc_profile"):
        from backends.cmodel.soc.backend import SocBackend

        return SocBackend(pack)
    return BACKENDS[name](pack)
