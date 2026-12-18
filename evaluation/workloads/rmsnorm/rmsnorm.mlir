module {
  func.func @ame_rmsnorm(%x: !llvm.ptr, %weight: !llvm.ptr, %out: !llvm.ptr, %n: i64) {
    %zero = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %init = arith.constant 0.0 : f32
    %eps = arith.constant 1.0e-5 : f32
    %sum = scf.for %i = %zero to %n step %one iter_args(%a = %init) -> f32 : i64 {
      %p = llvm.getelementptr %x[%i] : (!llvm.ptr, i64) -> !llvm.ptr, f32
      %v = llvm.load %p : !llvm.ptr -> f32
      %sq = arith.mulf %v, %v : f32
      %s = arith.addf %a, %sq : f32
      scf.yield %s : f32
    }
    %count = arith.sitofp %n : i64 to f32
    %mean = arith.divf %sum, %count : f32
    %var = arith.addf %mean, %eps : f32
    %den = llvm.intr.sqrt(%var) : (f32) -> f32
    scf.for %j = %zero to %n step %one : i64 {
      %p = llvm.getelementptr %x[%j] : (!llvm.ptr, i64) -> !llvm.ptr, f32
      %q = llvm.getelementptr %weight[%j] : (!llvm.ptr, i64) -> !llvm.ptr, f32
      %r = llvm.getelementptr %out[%j] : (!llvm.ptr, i64) -> !llvm.ptr, f32
      %v = llvm.load %p : !llvm.ptr -> f32
      %w = llvm.load %q : !llvm.ptr -> f32
      %norm = arith.divf %v, %den : f32
      %y = arith.mulf %norm, %w : f32
      llvm.store %y, %r : f32, !llvm.ptr
    }
    return
  }
}
