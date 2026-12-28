ENTRY(_start)
MEMORY { TCM (rwx) : ORIGIN = 0xc000000, LENGTH = 768K }
SECTIONS {
    .text : { *(.text.start) *(.text*) } > TCM
    .rodata : { *(.rodata*) *(.srodata*) } > TCM
    .data : { *(.data*) *(.sdata*) } > TCM
    .bss : { *(.bss*) *(.sbss*) } > TCM
}
