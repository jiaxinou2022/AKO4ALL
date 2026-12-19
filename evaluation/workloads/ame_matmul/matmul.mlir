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
      scf.for %i = %zero to %tiles step %one : i64 {
        %off = arith.muli %i, %stride : i64
        %ap = llvm.getelementptr %a[%off] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %bp = llvm.getelementptr %b[%zero] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %cp = llvm.getelementptr %out[%off] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %seed = llvm.mlir.undef : !m
        %as = llvm.mlir.undef : !acc
        %ac = ame.msettyp %seed, %dtype : (!m, i64) -> !m
        %bc = ame.msettyp %seed, %dtype : (!m, i64) -> !m
        %cc = ame.msettyp %seed, %dtype : (!m, i64) -> !m
        %cfg = ame.asettyp %as, %dtype : (!acc, i64) -> !acc
        %init = ame.mzero.2d.acc %cfg : (!acc) -> !acc
        %lhs = ame.mls.rm %ac, %ap : (!m, !llvm.ptr) -> !m
        %rhs = ame.mls.rm %bc, %bp : (!m, !llvm.ptr) -> !m
        %res = ame.mmulacc.2d %init, %lhs, %rhs : (!acc, !m, !m) -> !acc
        %tile = ame.mmov.m.a %cc, %res : (!m, !acc) -> !m
        ame.mss.rm %tile, %cp : (!m, !llvm.ptr) -> ()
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
