"""AKO configuration based on AME_gem5/example/ame_config.py."""

import argparse
import shlex
import sys

import m5
from m5.objects import (
    AddrRange,
    BadAddr,
    Bridge,
    DDR3_1600_8x8,
    HiFive,
    IOXBar,
    MemCtrl,
    PMAChecker,
    RiscvBareMetal,
    RiscvRTC,
    RiscvSemihosting,
    RiscvSystem,
    Root,
    SrcClockDomain,
    SystemXBar,
    VoltageDomain,
)
from m5.objects.BaseMinorCPU import makeMinorDefaultFUPool
from m5.objects.RiscvCPU import RiscvMinorCPU, RiscvAtomicSimpleCPU

parser = argparse.ArgumentParser()
parser.add_argument(
    "--cmd",
    required=True,
    help="bare-metal ELF and arguments",
)
parser.add_argument("--cpu", choices=("minor", "atomic"), required=True)
parser.add_argument("--mem-size", default="128MiB")
parser.add_argument(
    "--matrix-op-lat",
    type=int,
    default=16,
    help="Ztt MatrixUnit operation and issue latency in cycles",
)
parser.add_argument(
    "--vector-op-lat",
    type=int,
    default=6,
    help="non-memory RVV VectorUnit operation latency in cycles",
)
parser.add_argument("--roi-pcs", nargs="*", type=int, default=[])
args = parser.parse_args()
atomic = args.cpu == "atomic"
if atomic == bool(args.roi_pcs):
    parser.error("only timing mode requires ROI PCs")
if args.matrix_op_lat < 1 or args.vector_op_lat < 1:
    parser.error("Matrix and Vector latencies must be positive")
command = shlex.split(args.cmd)
if not command:
    parser.error("--cmd must contain a bare-metal ELF")

memory_start = 0x7FFFF000
reset_vector_size = 0x1000

system = RiscvSystem()
system.mem_mode = "atomic" if atomic else "timing"
system.mem_ranges = [
    AddrRange(
        start=memory_start,
        size=args.mem_size,
    )
]
system.workload = RiscvBareMetal(
    bootloader=command[0],
    semihosting=RiscvSemihosting(
        cmd_line=" ".join(command),
        files_root_dir="/",
    ),
)

system.iobus = IOXBar()
system.membus = SystemXBar()
system.membus.badaddr_responder = BadAddr(warn_access="warn")
system.membus.default = system.membus.badaddr_responder.pio
system.system_port = system.membus.cpu_side_ports

system.platform = HiFive()
system.platform.rtc = RiscvRTC(frequency="100MHz")
system.platform.clint.int_pin = system.platform.rtc.int_pin
system.platform.pci_host.internal_connect()
system.platform.pci_host.connect_upper_bus(system.iobus, True)
system.platform.attachOnChipIO(system.membus)
system.platform.attachOffChipIO(system.iobus)
system.platform.attachPlic()
system.platform.setNumCores(1)

system.bridge = Bridge(delay="50ns")
system.bridge.mem_side_port = system.iobus.cpu_side_ports
system.bridge.cpu_side_port = system.membus.mem_side_ports
system.bridge.ranges = system.platform._off_chip_ranges()

system.iobridge = Bridge(delay="50ns", ranges=system.mem_ranges)
system.iobridge.cpu_side_port = system.iobus.mem_side_ports
system.iobridge.mem_side_port = system.membus.cpu_side_ports

system.cache_line_size = 64
system.voltage_domain = VoltageDomain(voltage="1V")
system.clk_domain = SrcClockDomain(clock="1GHz", voltage_domain=system.voltage_domain)
system.cpu_clk_domain = SrcClockDomain(clock="1GHz", voltage_domain=VoltageDomain())

system.cpu = (
    RiscvAtomicSimpleCPU(clk_domain=system.cpu_clk_domain, cpu_id=0)
    if atomic
    else RiscvMinorCPU(
        clk_domain=system.cpu_clk_domain,
        cpu_id=0,
        executeFuncUnits=makeMinorDefaultFUPool(
            matrix_op_lat=args.matrix_op_lat,
            vector_op_lat=args.vector_op_lat,
        ),
    )
)
system.cpu.icache_port = system.membus.cpu_side_ports
system.cpu.dcache_port = system.membus.cpu_side_ports
system.cpu.createInterruptController()
system.cpu.createThreads()

system.cpu.mmu.pma_checker = PMAChecker(
    uncacheable=[
        *system.platform._on_chip_ranges(),
        *system.platform._off_chip_ranges(),
    ]
)

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8(range=system.mem_ranges[0])
system.mem_ctrl.port = system.membus.mem_side_ports

if atomic:
    if (
        not isinstance(system.cpu, RiscvAtomicSimpleCPU)
        or str(system.mem_mode) != "atomic"
    ):
        raise RuntimeError("Atomic CPU/memory mismatch")
    root = Root(full_system=True, system=system)
    m5.instantiate()
    sys.exit(m5.simulate().getCode())
roi_pcs = args.roi_pcs
