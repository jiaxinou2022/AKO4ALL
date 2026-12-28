Lessons from released GLM-5.4 traces (runtime profile, 2026-12-28)
- Odd byte strides invalidate the natural alignment assumed on vector accesses. Current Buddy accepts <alignment = 1>. Attribute dictionaries in braces failed. See glm54-cm-expand, a603f27d.
- The 16-byte RVV path had 15 tail bytes at width 63. Width 1 or 7 regressed by 57 steps because it never ran the vector body. Preserve short rows, arbitrary mapping and front padding.
- dense<...> constants are blocked. llvm.mlir.zero : vector<16xi8> passed. vector.splat failed to parse. Keep SSA induction types and GEP element units consistent.
- The earlier scalar i32 matrix kernel reused B. In the SoC profile only use the specified native Ztt API with packed byte strides. No gem5 instruction costs apply. Model steps include the slowest active hart. PPMU awake measures non-halted time including waits.

SoC profile observations from two separate GLM sessions (2026-12-28)
- Both found fewer native submissions useful. With 16 tiles on four harts each receives 4 local tiles. M=16 fits this shard in a single invocation. Preserve arbitrary 1..256 totals, uneven shards and residual tiles. A 32-row call handles at most 8 tiles.
- Index units matter. For step=8 the induction variable is already the tile offset. Multiply it by 128 (A) and 512 (D) bytes. Only a block ordinal stepping by ONE can use 1024 and 4096. The 429-step run 99371647 failed on 256 tiles. A 33-tile check now forces a second call on at least one hart.
- Fewer retired instructions need not mean proportionally fewer steps. On the released matrix candidate, 2 to 4 harts took 465 to 427 steps. Total retired rose from 176 to 343. Inspect all harts and the slowest halt. Never infer a load or stall latency just from a high PC sample count.
- With local Buddy use arith.cmpi sgt, %a, %b : i64 (comma after sgt). For scf.while see mlir_idioms. Two parser failures on the signature do not demonstrate that the dialect is absent.

SoC expand_tail (glm54-soc-expand, 5246209b)
- At 63 bytes, replacing the scalar tail with an overlapping last vector and nesting token/route loops gave 2942 -> 1997 steps. A 32-byte path gave 1250. Retired went 1181 -> 428 -> 346 while RVV requests went 47 -> 62 -> 52. Check actual counts for each lowering.
- For both copying and zeroing, a last vector at width minus V requires width >= V. If the bulk loop already covered an exact multiple, this repeats an entire vector. Test widths V-1, V, V+1, short scalar rows and larger inputs separately. At 16 bytes, 2 tokens and top-3 shuffled, steps rose 677 -> 1156. At 4096 bytes they fell 103187 -> 54857. Preserve arbitrary byte alignment, token stride, shuffled mappings and front padding.
- Four retries on iter_args failed before timing. See scf_idioms for the tested i64 induction signature. Read the diagnostic and verify the types before renaming SSA variables.
