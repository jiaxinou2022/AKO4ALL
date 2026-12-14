# Inserted before instantiation in the upstream timing configuration.
from m5.objects import PcCountTracker, PcCountTrackerManager
from m5.params import PcCountPair

targets = [PcCountPair(pc, 1) for pc in roi_pcs]
system.ptmanager = PcCountTrackerManager(targets=targets)
system.cpu.tracker = PcCountTracker(core=system.cpu, targets=targets,
                                    ptmanager=system.ptmanager)
root = Root(full_system=True, system=system)
m5.instantiate()
while True:
    event = m5.simulate()
    if event.getCause() != "simpoint starting point found":
        break
    print("ROI_TICK", m5.curTick())
    m5.stats.dump()
sys.exit(event.getCode())
