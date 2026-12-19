OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { ram (rwx) : ORIGIN = 0x80000000, LENGTH = 128M }
SECTIONS {
  . = ORIGIN(ram);
  .text : ALIGN(16) { KEEP(*(.text.init)) *(EXCLUDE_FILE (*get_fused_mapping.o *expand_to_fused.o *matmul.o *rmsnorm.o) .text .text.*)
  } > ram
  .mapping 0x80010000 : ALIGN(64) { *get_fused_mapping.o(.text .text.*) } > ram
  .expand 0x80020000 : ALIGN(64) { *expand_to_fused.o(.text .text.*) } > ram
  .standalone 0x80030000 : ALIGN(64) { *matmul.o(.text .text.*) *rmsnorm.o(.text .text.*) } > ram
  .rodata 0x80040000 : ALIGN(16) { *(.rodata .rodata.*) *(.srodata .srodata.*) } > ram
  .data : ALIGN(16) {
    PROVIDE(__global_pointer$ = . + 0x800);
    *(.data .data.*) *(.sdata .sdata.*)
  } > ram
  .bss (NOLOAD) : ALIGN(16) {
    __bss_start = .;
    *(.bss .bss.*) *(.sbss .sbss.*) *(COMMON)
    . = ALIGN(16);
    __bss_end = .;
  } > ram
  /* Scratch buffers are initialized on demand, outside CRT's BSS clearing. */
  /* Keep input/output and stack addresses identical across A/B code layouts. */
  ASSERT(__bss_end <= 0x81000000, "image overlaps the fixed scratch arena")
  .noinit 0x81000000 (NOLOAD) : ALIGN(64) { *(.noinit) } > ram
  .stack (NOLOAD) : ALIGN(16) {
    __stack_bottom = .;
    . += 4M;
    __stack_top = .;
  } > ram
  /DISCARD/ : { *(.comment) *(.note .note.*) *(.eh_frame .eh_frame.*) }
}
