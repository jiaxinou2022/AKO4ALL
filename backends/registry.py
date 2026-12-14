from backends.cmodel.backend import CModelBackend
from backends.gem5.backend import Gem5Backend

from backends.gem5.legacy import LegacyBenchmark

BACKENDS = {"legacy": LegacyBenchmark, "gem5": Gem5Backend, "cmodel": CModelBackend}


def get_backend(name, pack):
    if name not in BACKENDS:
        raise ValueError(f"unknown backend {name}")
    return BACKENDS[name](pack)
