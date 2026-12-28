module {
  func.func private @ako_ztt(!llvm.ptr, !llvm.ptr, !llvm.ptr, i64)
  func.func @ako_kernel(%a: !llvm.ptr, %b: !llvm.ptr, %out: !llvm.ptr, %tiles: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %four = arith.constant 4 : i64
    %eight = arith.constant 8 : i64
    %maxRows = arith.constant 32 : i64
    %aStep = arith.constant 128 : i64
    %outStep = arith.constant 512 : i64
    %mask = arith.constant -8 : i64
    %pb = llvm.getelementptr %b[%z] : (!llvm.ptr, i64) -> !llvm.ptr, i8
    %ub = arith.subi %tiles, %eight : i64
    scf.for %t = %z to %ub step %eight : i64 {
      %ai = arith.muli %t, %aStep : i64
      %oi = arith.muli %t, %outStep : i64
      %pa = llvm.getelementptr %a[%ai] : (!llvm.ptr, i64) -> !llvm.ptr, i8
      %po = llvm.getelementptr %out[%oi] : (!llvm.ptr, i64) -> !llvm.ptr, i8
      func.call @ako_ztt(%pa, %pb, %po, %maxRows) : (!llvm.ptr, !llvm.ptr, !llvm.ptr, i64) -> ()
    }
    %tm1 = arith.subi %tiles, %one : i64
    %done = arith.andi %tm1, %mask : i64
    %left = arith.subi %tiles, %done : i64
    %rows = arith.muli %left, %four : i64
    %ai = arith.muli %done, %aStep : i64
    %oi = arith.muli %done, %outStep : i64
    %pa = llvm.getelementptr %a[%ai] : (!llvm.ptr, i64) -> !llvm.ptr, i8
    %po = llvm.getelementptr %out[%oi] : (!llvm.ptr, i64) -> !llvm.ptr, i8
    func.call @ako_ztt(%pa, %pb, %po, %rows) : (!llvm.ptr, !llvm.ptr, !llvm.ptr, i64) -> ()
    return %z : i64
  }
}
