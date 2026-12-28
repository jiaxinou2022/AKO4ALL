.option norvc
.section .text.start,"ax"
# SYSCTRL supplies separate entry points. Each hart owns a 64 KiB stack.
.globl _start, ako_entry_1, ako_entry_2, ako_entry_3
_start:
    li s0, 0
    j .Lboot
ako_entry_1:
    li s0, 1
    j .Lboot
ako_entry_2:
    li s0, 2
    j .Lboot
ako_entry_3:
    li s0, 3
.Lboot:
    li sp, 0x0c100000
    slli t0, s0, 16
    sub sp, sp, t0
    slli t0, s0, 6
    la s1, ako_request
    add s1, s1, t0
    ld a0, 0(s1)
    ld a1, 8(s1)
    ld a2, 16(s1)
    ld a3, 24(s1)
    ld a4, 32(s1)
    ld a5, 40(s1)
    ld a6, 48(s1)
    fence
    nop
    jal ra, ako_kernel
    fence
    nop
    sd a0, 56(s1)
    wfi

.section .data,"aw"
.balign 64
.globl ako_request
.size ako_request,256
ako_request:
    .zero 256
