KmhSoc StandardV1 SoC mode. Rank by model_steps from SYSCTRL start to all harts idle.
Pass target_id=ra_cmodel, backend=cmodel. Read soc_counters, get_hart_counters, diff_runs.
PPMU awake counts non-halted steps. Null means not wired. Offload counts are accepted requests.
ame_matmul: the host pre-packs contract i32 values [-16,16] losslessly as signed i8. B is transposed.
Each hart sees %tiles LOCAL consecutive 4x4 tiles of A and output, and the same B. Total tiles 1..256.
Use only func.call @ako_ztt(%pa,%pb,%po,%rows) for memory and compute. It handles M=%rows (4..32, multiple of four), N=K=4 with zero i32 accumulator. A advances 128 bytes per tile. Output advances 512 bytes per tile. B stays fixed. Keep llvm.getelementptr on %a and %b, use i8 byte offsets. Preserve declaration and kernel ABI. Do not overrun a partial block.
expand_tail: single hart. Any vector access to a byte row requires <alignment = 1>. Retain all tails and padding. See mlir_idioms, scf_idioms and experience.
Read retrieved_cards first. Use query="scf.for" or a keyword such as "stride" to look up examples and evidence.
