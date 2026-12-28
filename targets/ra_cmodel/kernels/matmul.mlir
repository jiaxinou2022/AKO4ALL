module {
  func.func @ako_kernel(%a: !llvm.ptr, %b: !llvm.ptr, %out: !llvm.ptr, %tiles: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %four = arith.constant 4 : i64
    %zero = arith.constant 0 : i32
    %rows = arith.muli %tiles, %four : i64
    scf.for %i = %z to %rows step %one : i64 {
      %row = arith.muli %i, %four : i64
      scf.for %j = %z to %four step %one : i64 {
        %sum = scf.for %k = %z to %four step %one iter_args(%s = %zero) -> (i32) : i64 {
          %ai = arith.addi %row, %k : i64
          %off = arith.muli %k, %four : i64
          %bi = arith.addi %off, %j : i64
          %pa = llvm.getelementptr %a[%ai] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %pb = llvm.getelementptr %b[%bi] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %x = llvm.load %pa : !llvm.ptr -> i32
          %y = llvm.load %pb : !llvm.ptr -> i32
          %prod = arith.muli %x, %y : i32
          %next = arith.addi %s, %prod : i32
          scf.yield %next : i32
        }
        %oi = arith.addi %row, %j : i64
        %po = llvm.getelementptr %out[%oi] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        llvm.store %sum, %po : i32, !llvm.ptr
      }
    }
    return %z : i64
  }
}
