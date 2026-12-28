.option norvc
.section .text.start,"ax"
.globl _start
_start:
    la t0, ako_request
    ld a0, 0(t0)
    ld a1, 8(t0)
    ld a2, 16(t0)
    ld a3, 24(t0)
    ld a4, 32(t0)
    ld a5, 40(t0)
    ld a6, 48(t0)
    fence
    nop
    jal ra, ako_kernel
    fence
    nop
    la t0, ako_request
    sd a0, 56(t0)
    wfi

.section .data,"aw"
.balign 8
.globl ako_request
.size ako_request,64
ako_request:
    .zero 64
