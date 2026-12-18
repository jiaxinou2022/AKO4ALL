# AKO-Sim

Follow [ako-sim-opt](skills/ako-sim-opt/SKILL.md) and read HINTS.md. Run the six AKO MCP tools autonomously, falling back to the equivalent JSON CLI from the repository root if available and permitted. Do not send patches for another person to evaluate.

Start with get_target_info and establish a measured baseline. Give a falsifiable numerical hypothesis before each direct candidate MLIR edit. Precheck, evaluate, then request diff_runs against the actual parent. After two unsuccessful measured changes on a route, restore best and change direction. Keep each workload in its own task. Record decisions in ITERATIONS.md.

During kernel optimization preserve the harness, original sources, golden inputs, ROI, workload definitions and target configuration. Edit only the dedicated candidate. Never rank a failed or unaudited run. Keep traces local and bounded.
