module {
  func.func private @ako_ztt(!llvm.ptr, !llvm.ptr, !llvm.ptr, i64)
  func.func @ako_kernel(%a: !llvm.ptr, %b: !llvm.ptr, %out: !llvm.ptr, %tiles: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %rows = arith.constant 4 : i64
    %aStep = arith.constant 128 : i64
    %outStep = arith.constant 512 : i64
    %pb = llvm.getelementptr %b[%z] : (!llvm.ptr, i64) -> !llvm.ptr, i8
    scf.for %t = %z to %tiles step %one : i64 {
      %ai = arith.muli %t, %aStep : i64
      %oi = arith.muli %t, %outStep : i64
      %pa = llvm.getelementptr %a[%ai] : (!llvm.ptr, i64) -> !llvm.ptr, i8
      %po = llvm.getelementptr %out[%oi] : (!llvm.ptr, i64) -> !llvm.ptr, i8
      func.call @ako_ztt(%pa, %pb, %po, %rows) : (!llvm.ptr, !llvm.ptr, !llvm.ptr, i64) -> ()
    }
    return %z : i64
  }
}
