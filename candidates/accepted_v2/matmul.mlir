// Batched form of Buddy AMEDialect/ame-matmul-demo.mlir, signed i32.
!m = !llvm.target<"riscv.ztt.matrix", i32, 4, 4>
!acc = !llvm.target<"riscv.ztt.acc", i32, 4, 4>
module {
  func.func @ame_matmul(%a: !llvm.ptr, %b: !llvm.ptr, %out: !llvm.ptr, %tiles: i64) -> i32 {
    %zero = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %stride = arith.constant 16 : i64
    %c128 = arith.constant 128 : i64
    %four = arith.constant 8 : i64
    %dtype = arith.constant 1073741856 : i64
    %owner = ame.acquire %zero : (i64) -> i64
    %bit = arith.andi %owner, %one : i64
    %owned = arith.cmpi ne, %bit, %zero : i64
    %rc = scf.if %owned -> (i32) {
      llvm.inline_asm has_side_effects "csrw amestatus, zero", "~{memory}" : () -> ()
      %main = arith.divui %tiles, %four : i64
      %rem = arith.remui %tiles, %four : i64
      %main_elems = arith.muli %main, %c128 : i64
      %a_main_end = llvm.getelementptr %a[%main_elems] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %ap0 = llvm.getelementptr %a[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %bp0 = llvm.getelementptr %b[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %cp0 = llvm.getelementptr %out[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %has_main = arith.cmpi ne, %main, %zero : i64
      scf.if %has_main {
        %done:3 = scf.while (%ap = %ap0, %bp = %bp0, %cp = %cp0)
            : (!llvm.ptr, !llvm.ptr, !llvm.ptr) -> (!llvm.ptr, !llvm.ptr, !llvm.ptr) {
          %seed0 = llvm.mlir.undef : !m
          %as0 = llvm.mlir.undef : !acc
          %ac0 = ame.msettyp %seed0, %dtype : (!m, i64) -> !m
          %bc0 = ame.msettyp %seed0, %dtype : (!m, i64) -> !m
          %cc0 = ame.msettyp %seed0, %dtype : (!m, i64) -> !m
          %cfg0 = ame.asettyp %as0, %dtype : (!acc, i64) -> !acc
          %init0 = ame.mzero.2d.acc %cfg0 : (!acc) -> !acc
          %lhs0 = ame.mls.rm %ac0, %ap : (!m, !llvm.ptr) -> !m
          %rhs0 = ame.mls.rm %bc0, %bp : (!m, !llvm.ptr) -> !m
          %res0 = ame.mmulacc.2d %init0, %lhs0, %rhs0 : (!acc, !m, !m) -> !acc
          %tile0 = ame.mmov.m.a %cc0, %res0 : (!m, !acc) -> !m
          ame.mss.rm %tile0, %cp : (!m, !llvm.ptr) -> ()
          %ap1 = llvm.getelementptr %ap[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp1 = llvm.getelementptr %cp[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed1 = llvm.mlir.undef : !m
          %as1 = llvm.mlir.undef : !acc
          %ac1 = ame.msettyp %seed1, %dtype : (!m, i64) -> !m
          %bc1 = ame.msettyp %seed1, %dtype : (!m, i64) -> !m
          %cc1 = ame.msettyp %seed1, %dtype : (!m, i64) -> !m
          %cfg1 = ame.asettyp %as1, %dtype : (!acc, i64) -> !acc
          %init1 = ame.mzero.2d.acc %cfg1 : (!acc) -> !acc
          %lhs1 = ame.mls.rm %ac1, %ap1 : (!m, !llvm.ptr) -> !m
          %rhs1 = ame.mls.rm %bc1, %bp : (!m, !llvm.ptr) -> !m
          %res1 = ame.mmulacc.2d %init1, %lhs1, %rhs1 : (!acc, !m, !m) -> !acc
          %tile1 = ame.mmov.m.a %cc1, %res1 : (!m, !acc) -> !m
          ame.mss.rm %tile1, %cp1 : (!m, !llvm.ptr) -> ()
          %ap2 = llvm.getelementptr %ap1[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp2 = llvm.getelementptr %cp1[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed2 = llvm.mlir.undef : !m
          %as2 = llvm.mlir.undef : !acc
          %ac2 = ame.msettyp %seed2, %dtype : (!m, i64) -> !m
          %bc2 = ame.msettyp %seed2, %dtype : (!m, i64) -> !m
          %cc2 = ame.msettyp %seed2, %dtype : (!m, i64) -> !m
          %cfg2 = ame.asettyp %as2, %dtype : (!acc, i64) -> !acc
          %init2 = ame.mzero.2d.acc %cfg2 : (!acc) -> !acc
          %lhs2 = ame.mls.rm %ac2, %ap2 : (!m, !llvm.ptr) -> !m
          %rhs2 = ame.mls.rm %bc2, %bp : (!m, !llvm.ptr) -> !m
          %res2 = ame.mmulacc.2d %init2, %lhs2, %rhs2 : (!acc, !m, !m) -> !acc
          %tile2 = ame.mmov.m.a %cc2, %res2 : (!m, !acc) -> !m
          ame.mss.rm %tile2, %cp2 : (!m, !llvm.ptr) -> ()
          %ap3 = llvm.getelementptr %ap2[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp3 = llvm.getelementptr %cp2[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed3 = llvm.mlir.undef : !m
          %as3 = llvm.mlir.undef : !acc
          %ac3 = ame.msettyp %seed3, %dtype : (!m, i64) -> !m
          %bc3 = ame.msettyp %seed3, %dtype : (!m, i64) -> !m
          %cc3 = ame.msettyp %seed3, %dtype : (!m, i64) -> !m
          %cfg3 = ame.asettyp %as3, %dtype : (!acc, i64) -> !acc
          %init3 = ame.mzero.2d.acc %cfg3 : (!acc) -> !acc
          %lhs3 = ame.mls.rm %ac3, %ap3 : (!m, !llvm.ptr) -> !m
          %rhs3 = ame.mls.rm %bc3, %bp : (!m, !llvm.ptr) -> !m
          %res3 = ame.mmulacc.2d %init3, %lhs3, %rhs3 : (!acc, !m, !m) -> !acc
          %tile3 = ame.mmov.m.a %cc3, %res3 : (!m, !acc) -> !m
          ame.mss.rm %tile3, %cp3 : (!m, !llvm.ptr) -> ()
          %ap4 = llvm.getelementptr %ap3[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp4 = llvm.getelementptr %cp3[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed4 = llvm.mlir.undef : !m
          %as4 = llvm.mlir.undef : !acc
          %ac4 = ame.msettyp %seed4, %dtype : (!m, i64) -> !m
          %bc4 = ame.msettyp %seed4, %dtype : (!m, i64) -> !m
          %cc4 = ame.msettyp %seed4, %dtype : (!m, i64) -> !m
          %cfg4 = ame.asettyp %as4, %dtype : (!acc, i64) -> !acc
          %init4 = ame.mzero.2d.acc %cfg4 : (!acc) -> !acc
          %lhs4 = ame.mls.rm %ac4, %ap4 : (!m, !llvm.ptr) -> !m
          %rhs4 = ame.mls.rm %bc4, %bp : (!m, !llvm.ptr) -> !m
          %res4 = ame.mmulacc.2d %init4, %lhs4, %rhs4 : (!acc, !m, !m) -> !acc
          %tile4 = ame.mmov.m.a %cc4, %res4 : (!m, !acc) -> !m
          ame.mss.rm %tile4, %cp4 : (!m, !llvm.ptr) -> ()
          %ap5 = llvm.getelementptr %ap4[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp5 = llvm.getelementptr %cp4[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed5 = llvm.mlir.undef : !m
          %as5 = llvm.mlir.undef : !acc
          %ac5 = ame.msettyp %seed5, %dtype : (!m, i64) -> !m
          %bc5 = ame.msettyp %seed5, %dtype : (!m, i64) -> !m
          %cc5 = ame.msettyp %seed5, %dtype : (!m, i64) -> !m
          %cfg5 = ame.asettyp %as5, %dtype : (!acc, i64) -> !acc
          %init5 = ame.mzero.2d.acc %cfg5 : (!acc) -> !acc
          %lhs5 = ame.mls.rm %ac5, %ap5 : (!m, !llvm.ptr) -> !m
          %rhs5 = ame.mls.rm %bc5, %bp : (!m, !llvm.ptr) -> !m
          %res5 = ame.mmulacc.2d %init5, %lhs5, %rhs5 : (!acc, !m, !m) -> !acc
          %tile5 = ame.mmov.m.a %cc5, %res5 : (!m, !acc) -> !m
          ame.mss.rm %tile5, %cp5 : (!m, !llvm.ptr) -> ()
          %ap6 = llvm.getelementptr %ap5[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp6 = llvm.getelementptr %cp5[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed6 = llvm.mlir.undef : !m
          %as6 = llvm.mlir.undef : !acc
          %ac6 = ame.msettyp %seed6, %dtype : (!m, i64) -> !m
          %bc6 = ame.msettyp %seed6, %dtype : (!m, i64) -> !m
          %cc6 = ame.msettyp %seed6, %dtype : (!m, i64) -> !m
          %cfg6 = ame.asettyp %as6, %dtype : (!acc, i64) -> !acc
          %init6 = ame.mzero.2d.acc %cfg6 : (!acc) -> !acc
          %lhs6 = ame.mls.rm %ac6, %ap6 : (!m, !llvm.ptr) -> !m
          %rhs6 = ame.mls.rm %bc6, %bp : (!m, !llvm.ptr) -> !m
          %res6 = ame.mmulacc.2d %init6, %lhs6, %rhs6 : (!acc, !m, !m) -> !acc
          %tile6 = ame.mmov.m.a %cc6, %res6 : (!m, !acc) -> !m
          ame.mss.rm %tile6, %cp6 : (!m, !llvm.ptr) -> ()
          %ap7 = llvm.getelementptr %ap6[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp7 = llvm.getelementptr %cp6[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed7 = llvm.mlir.undef : !m
          %as7 = llvm.mlir.undef : !acc
          %ac7 = ame.msettyp %seed7, %dtype : (!m, i64) -> !m
          %bc7 = ame.msettyp %seed7, %dtype : (!m, i64) -> !m
          %cc7 = ame.msettyp %seed7, %dtype : (!m, i64) -> !m
          %cfg7 = ame.asettyp %as7, %dtype : (!acc, i64) -> !acc
          %init7 = ame.mzero.2d.acc %cfg7 : (!acc) -> !acc
          %lhs7 = ame.mls.rm %ac7, %ap7 : (!m, !llvm.ptr) -> !m
          %rhs7 = ame.mls.rm %bc7, %bp : (!m, !llvm.ptr) -> !m
          %res7 = ame.mmulacc.2d %init7, %lhs7, %rhs7 : (!acc, !m, !m) -> !acc
          %tile7 = ame.mmov.m.a %cc7, %res7 : (!m, !acc) -> !m
          ame.mss.rm %tile7, %cp7 : (!m, !llvm.ptr) -> ()
          %ap8 = llvm.getelementptr %ap7[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp8 = llvm.getelementptr %cp7[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cont = llvm.icmp "ne" %ap8, %a_main_end : !llvm.ptr
          scf.condition(%cont) %ap8, %bp, %cp8 : !llvm.ptr, !llvm.ptr, !llvm.ptr
        } do {
        ^bb0(%ap: !llvm.ptr, %bp: !llvm.ptr, %cp: !llvm.ptr):
          scf.yield %ap, %bp, %cp : !llvm.ptr, !llvm.ptr, !llvm.ptr
        }
      }
      %has_rem = arith.cmpi ne, %rem, %zero : i64
      scf.if %has_rem {
        %a_rem = llvm.getelementptr %a[%main_elems] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %out_rem = llvm.getelementptr %out[%main_elems] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        scf.for %i = %zero to %rem step %one : i64 {
          %off = arith.muli %i, %stride : i64
          %ap = llvm.getelementptr %a_rem[%off] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %cp = llvm.getelementptr %out_rem[%off] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %seed = llvm.mlir.undef : !m
          %as = llvm.mlir.undef : !acc
          %ac = ame.msettyp %seed, %dtype : (!m, i64) -> !m
          %bc = ame.msettyp %seed, %dtype : (!m, i64) -> !m
          %cc = ame.msettyp %seed, %dtype : (!m, i64) -> !m
          %cfg = ame.asettyp %as, %dtype : (!acc, i64) -> !acc
          %init = ame.mzero.2d.acc %cfg : (!acc) -> !acc
          %lhs = ame.mls.rm %ac, %ap : (!m, !llvm.ptr) -> !m
          %rhs = ame.mls.rm %bc, %bp0 : (!m, !llvm.ptr) -> !m
          %res = ame.mmulacc.2d %init, %lhs, %rhs : (!acc, !m, !m) -> !acc
          %tile = ame.mmov.m.a %cc, %res : (!m, !acc) -> !m
          ame.mss.rm %tile, %cp : (!m, !llvm.ptr) -> ()
        }
      }
      %status = llvm.inline_asm has_side_effects "csrr $0, amestatus", "=r,~{memory}" : () -> i64
      ame.release : () -> ()
      %err = arith.trunci %status : i64 to i32
      scf.yield %err : i32
    } else {
      %unavailable = arith.constant 77 : i32
      scf.yield %unavailable : i32
    }
    return %rc : i32
  }
}
