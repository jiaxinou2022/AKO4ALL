"""Explicit BDL routing. Adding an active entity requires a policy decision."""

MATRIX = ["ame_matmul", "matmul"]
EXPAND = ["expand", "expand_tail", "展开", "向量访存"]
# units, directly useful for candidate edits / measurement, workload anchors
POLICY = {
    "scalar": ("scalar", True, []),
    "spm_epoch": ("memory", False, []),
    "spm_route": ("memory", True, []),
    "matrix_tlb": ("ztt memory", False, []),
    "event_debug": ("multicore", False, []),
    "cache": ("memory", False, []),
    "tcm": ("memory", False, []),
    "spm_banks": ("memory", False, []),
    "ddr": ("memory", False, []),
    "dma": ("dma memory", False, []),
    "event": ("multicore", False, []),
    "mix": ("scalar rvv ztt", False, []),
    "ppmu": ("ppmu", True, []),
    "rvv_width": ("rvv", True, EXPAND),
    "rvv_io": ("rvv memory", True, EXPAND),
    "ztt_regs": ("ztt", False, []),
    "un": ("ztt", False, []),
    "ztt_tiles": ("ztt", True, MATRIX),
    "ztt_types": ("ztt", False, []),
    "ztt_load": ("ztt memory", False, []),
    "ztt_store": ("ztt memory", False, []),
    "ztt_mma": ("ztt", False, []),
}


def dispatch(key):
    names, actionable, aliases = POLICY[key]
    units = names.split()
    return dict(
        execution_modes=[
            "soc" if set(units) & {"ppmu", "ztt", "multicore"} else "common"
        ],
        required_units=units,
        actionable_in_current_ir=actionable,
        workload_aliases=aliases,
    )
