BDLv1-mini manual pp. 3, 41. Nominal 500 MHz, vector width 256 bits, no e64, Ztt v0.7.
This adapter targets the archive's KmhSoc operator runtime. The measured memory map
uses 1 MiB TCM at 0x0c000000 and 2 MiB SPM at 0x10000000. Buffers are aligned
to 64 bytes, rows are dense. Keep to the declared integer ISA subset.
The i32 input matmul is portable arithmetic. Do not narrow inputs or use legacy AME.
The allocated window including guards must fit 2 MiB. Larger shapes are rejected.
No conversion from steps to seconds. No stall, cache or bandwidth measurements.
