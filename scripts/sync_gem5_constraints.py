"""Extract the direct-to-DRAM Minor configuration used by ame_current."""

import argparse
import configparser
import re
from pathlib import Path

import yaml

SPEC = Path(__file__).resolve().parents[1] / "targets/ame_current/hardware_spec.yaml"


def extract(path):
    cfg = configparser.ConfigParser(interpolation=None, strict=True)
    cfg.optionxform = str
    cfg.read(path)
    cpu = cfg["system.cpu"]
    dram = cfg["system.mem_ctrl.dram"]
    if not (
        all(
            cpu[p].startswith("system.membus.cpu_side_ports")
            for p in ("icache_port", "dcache_port")
        )
        and cfg["system.mem_ctrl"]["port"].startswith("system.membus.mem_side_ports")
    ):
        raise ValueError("unexpected cache/bus topology, review before synchronizing")
    units = {}
    for name in cfg.sections():
        if not re.fullmatch(r"system.cpu.executeFuncUnits.funcUnits\d+", name):
            continue
        fu = cfg[name]
        classes = cfg[fu["opClasses"]]["opClasses"].split()
        units[name.rsplit(".", 1)[1]] = dict(
            op_lat=int(fu["opLat"]),
            issue_lat=int(fu["issueLat"]),
            classes=[cfg[c]["opClass"] for c in classes],
        )
    verified = dict(
        has_l1_cache=False,
        has_l2_cache=False,
        execute_issue_limit=int(cpu["executeIssueLimit"]),
        fetch1_fetch_limit=int(cpu["fetch1FetchLimit"]),
        fetch1_line_width_config=int(cpu["fetch1LineWidth"]),
        cache_line_bytes=int(cfg["system"]["cache_line_size"]),
        membus_width_bytes=int(cfg["system.membus"]["width"]),
        dram_interfaces=sum(
            cfg[s].get("type") == "DRAMInterface" for s in cfg.sections()
        ),
        dram={
            k: int(dram[k])
            for k in (
                "burst_length",
                "device_bus_width",
                "devices_per_rank",
                "ranks_per_channel",
            )
        },
        dram_ticks={k: int(dram[k]) for k in ("tCK", "tCL", "tRCD", "tRP", "tBURST")},
    )
    for op, key in [
        ("IntAlu", "int_alu"),
        ("IntMult", "int_mul"),
        ("IntDiv", "int_div"),
        ("Matrix", "matrix"),
        ("MemRead", "mem_read"),
        ("MemWrite", "mem_write"),
    ]:
        latencies = {
            (u["op_lat"], u["issue_lat"]) for u in units.values() if op in u["classes"]
        }
        if len(latencies) != 1:
            raise ValueError(f"ambiguous or missing {op}")
        verified[key + "_op_lat"], verified[key + "_issue_lat"] = latencies.pop()
    verified["functional_units"] = units
    return dict(
        verified_from_config=verified,
        assumed=dict(bandwidth_util_threshold=0.30, ifetch_share_threshold=0.50),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("config", type=Path)
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    block = yaml.safe_dump(
        dict(microarch_constraints=extract(a.config)),
        sort_keys=False,
        default_flow_style=None,
        width=100,
    )
    if a.write:
        SPEC.write_text(SPEC.read_text().partition("microarch_constraints:")[0] + block)
    else:
        print(block, end="")
