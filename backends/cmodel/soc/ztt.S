# Ztt v0.7 signed i8 x i8 -> i32. This trusted leaf is linked before
# the candidate. The assembler here does not know the 0x2b format.
.option norvc
.text
.macro ztt op, dst, src1, src2
    .word ((\op << 25) | (\src2 << 20) | (\src1 << 15) | (\dst << 7) | 0x2b)
.endm
.globl ako_ztt
.type ako_ztt,@function
ako_ztt:
    # a0 = A, a1 = B-transposed, a2 = D, a3 = rows (4..32).
    # M1/M2 use 32-byte rows. Acc0 uses 128-byte rows.
    li t1, 0x40080008
    ztt 0x51, 1, 6, 3
    ztt 0x51, 2, 6, 3
    li t1, 0x40000020
    ztt 0x51, 8, 6, 1
    ztt 0x53, 0, 13, 0
    li t1, 4
    ztt 0x53, 0, 6, 1
    ztt 0x53, 0, 6, 2
    li t2, 32
    li t3, 0x101fe000
    ztt 0x54, 1, 10, 7
    ztt 0x54, 18, 11, 7
    li t2, 128
    ztt 0x54, 8, 28, 7
    ztt 0x4a, 8, 1, 2
    ztt 0x56, 8, 12, 7
    ret
.size ako_ztt, .-ako_ztt
