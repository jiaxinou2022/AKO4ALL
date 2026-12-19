// Batched form of Buddy AMEDialect/ame-matmul-demo.mlir, signed i32.
!m = !llvm.target<"riscv.ztt.matrix", i32, 4, 4>
!acc = !llvm.target<"riscv.ztt.acc", i32, 4, 4>
module {
  func.func @ame_matmul(%a: !llvm.ptr, %b: !llvm.ptr, %out: !llvm.ptr, %tiles: i64) -> i32 {
    %zero = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %stride = arith.constant 16 : i64
    %dtype = arith.constant 1073741856 : i64
    %owner = ame.acquire %zero : (i64) -> i64
    %bit = arith.andi %owner, %one : i64
    %owned = arith.cmpi ne, %bit, %zero : i64
    %rc = scf.if %owned -> (i32) {
      llvm.inline_asm has_side_effects "csrw amestatus, zero", "~{memory}" : () -> ()
      %bp = llvm.getelementptr %b[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %seed = llvm.mlir.undef : !m
      %as = llvm.mlir.undef : !acc
      %bc = ame.msettyp %seed, %dtype : (!m, i64) -> !m
      %rhs0 = ame.mls.rm %bc, %bp : (!m, !llvm.ptr) -> !m
      %ac0 = ame.msettyp %seed, %dtype : (!m, i64) -> !m
      %cc0 = ame.msettyp %seed, %dtype : (!m, i64) -> !m
      %cfg0 = ame.asettyp %as, %dtype : (!acc, i64) -> !acc
      %a0 = llvm.getelementptr %a[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %c0 = llvm.getelementptr %out[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %end_off = arith.muli %tiles, %stride : i64
      %a_end = llvm.getelementptr %a[%end_off] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      scf.while (%ap = %a0, %cp = %c0, %rhs = %rhs0, %lseed = %ac0, %tseed = %cc0, %aseed = %cfg0)
          : (!llvm.ptr, !llvm.ptr, !m, !m, !m, !acc) -> (!llvm.ptr, !llvm.ptr, !m, !m, !m, !acc) {
        %more = llvm.icmp "ne" %ap, %a_end : !llvm.ptr
        scf.condition(%more) %ap, %cp, %rhs, %lseed, %tseed, %aseed
            : !llvm.ptr, !llvm.ptr, !m, !m, !m, !acc
      } do {
      ^bb0(%ap: !llvm.ptr, %cp: !llvm.ptr, %rhs: !m, %lseed: !m, %tseed: !m, %aseed: !acc):
        %init = ame.mzero.2d.acc %aseed : (!acc) -> !acc
        %lhs = ame.mls.rm %lseed, %ap : (!m, !llvm.ptr) -> !m
        %res = ame.mmulacc.2d %init, %lhs, %rhs : (!acc, !m, !m) -> !acc
        %tile = ame.mmov.m.a %tseed, %res : (!m, !acc) -> !m
        ame.mss.rm %tile, %cp : (!m, !llvm.ptr) -> ()
        %apn = llvm.getelementptr %ap[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %cpn = llvm.getelementptr %cp[%stride] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        scf.yield %apn, %cpn, %rhs, %lhs, %tile, %res
            : !llvm.ptr, !llvm.ptr, !m, !m, !m, !acc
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
