# AKO-Sim · mapping_small

**29,323 → 28,536 ROI cycles** · 1.0276×

local | unspecified | api, cli

| Run | Hypothesis | Cycles | Target fell |
|---|---|---:|---|
| 20261214T054412612557-07aa3382 | Baseline on published mapping_small inputs | 29323 | — |
| 20261214T054612812790-7f550444 | [write_bytes] Skip inverse initialization for valid routes by storing -1 only in the invalid branch. | 33953 | yes |
| 20261214T054615677260-70ad8206 | [instructions] Bound prefix row traversal to occupied rows to skip work on partial tiles. | 28964 | yes |
| 20261214T054618485073-3d49e27b | [IntDiv] Use mask rounding for power-of-two alignment, keeping the general division fallback. | 28536 | yes |

## Metrics

| Metric | Value |
|---|---:|
| best_run | 20261214T054618485073-3d49e27b |
| evaluations | 4 |
| compile_rate | 100.00% |
| audit_rate | 100.00% |
| functional_rate | 100.00% |
| acceptance_rate | 100.00% |
| acceptance_checks | 1 |
| profile_rate | 100.00% |
| invalid_request_rate | 0.00% |
| saved_timing_runs | 0 |
| hypothesis_hit_rate | 100.00% |
| tagged_trials | 3 |
| delta_effective_compute_util | +0.00781 pp |
| delta_roofline_efficiency | +0.01076 pp |

## Profile calls

- get_isa_mix × 1
- get_memory_hierarchy × 1
- get_stall_breakdown × 1
- get_hotspot_pcs × 2
- get_pipeline_window × 1
- diff_runs × 3

Rates use attempted stages. Profile rate counts distinct successful rounds followed by a query. A hit means a tagged metric fell versus the previous passing round. Held-out checks cover only the indicated number of runs. See the JSON for hashes and deltas.
