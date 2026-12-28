RA CModel v1.0.0 · KmhSoc, one hart, SPM operands, TCM ELF.
Set target_id=ra_cmodel for info, precheck and eval. Set backend=cmodel for eval.
Only expand_tail and ame_matmul. Preserve @ako_kernel ABI, return i64 zero.
Minimize model_steps (roi_cycles compatibility alias, includes startup through idle).
Use guest retired instructions and get_hotspot_pcs step samples, diff_runs.
Topics: hardware_constraints, pitfalls, mlir_idioms.
