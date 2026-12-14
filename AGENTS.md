# AKO-Sim

Follow [the optimization workflow](skills/ako-sim-opt/SKILL.md). Read HINTS.md for local constraints and record decisions in ITERATIONS.md. Use the four MCP tools if present. Otherwise use the equivalent JSON CLI from the repository root via `python3 -m interfaces.cli`. Start with `target-info`.

State a falsifiable hypothesis before editing a candidate. Change only candidate kernels. Preserve the harness, inputs, golden reference, ROI, workload definitions and target configuration. Never rank a failed or unaudited run. Keep traces local and bounded. Use separate tasks for different experiments.
