1. Whole-guest model_steps are not hardware cycles. No gem5 costs or counters.
2. Use RV64IM and approved RVV integer ops only. No legacy AME, e64 vectors or inline assembly.
3. Preserve every tail, arbitrary positions and either end padding. Vector loads and stores on byte rows require <alignment = 1>.
4. Keep input argument names and direct llvm.getelementptr accesses, read only inputs.
