RA CModel v1.0.0 · KmhSoc, one hart by default, SPM operands, TCM ELF.
Set target_id=ra_cmodel for info, precheck and eval. Set backend=cmodel for eval.
Only expand_tail and ame_matmul. Preserve @ako_kernel ABI, return i64 zero.
Minimize model_steps (roi_cycles compatibility alias, includes startup through idle).
Use guest retired instructions and get_hotspot_pcs step samples, diff_runs.
Use retrieved_cards for relevant evidence. Pass query="scf.for" or another operation for syntax examples.
Topics: hardware_constraints, pitfalls, mlir_idioms, scf_idioms, experience.

For SoC mode (native Ztt, PPMU and multi-hart), launch with AKO_RA_PROFILE=soc1, soc2 or soc4. Use a fresh task. See soc and experience.
