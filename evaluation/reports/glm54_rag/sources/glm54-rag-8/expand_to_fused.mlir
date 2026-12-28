module {
  func.func @ako_kernel(%x: !llvm.ptr, %mapping: !llvm.ptr, %experts: !llvm.ptr, %out: !llvm.ptr, %n: i64, %k: i64, %width: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %three = arith.constant 3 : i64
    %vwidth = arith.constant 32 : i64
    %zero = arith.constant 0 : i8
    %zv = llvm.mlir.zero : vector<32xi8>
    %rows = arith.muli %n, %k : i64
    %capacity = arith.addi %rows, %three : i64
    %tail_start = arith.subi %width, %vwidth : i64
    %wide = arith.cmpi sge, %width, %vwidth : i64
    scf.for %i = %z to %capacity step %one : i64 {
      %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %e = llvm.load %ep : !llvm.ptr -> i32
      %null = arith.constant 0 : i32
      %pad = arith.cmpi slt, %e, %null : i32
      scf.if %pad {
        %base = arith.muli %i, %width : i64
        scf.if %wide {
          scf.for %j = %z to %tail_start step %vwidth : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv, %p <alignment = 1> : vector<32xi8>, !llvm.ptr
          }
          %tidx = arith.addi %base, %tail_start : i64
          %tp = llvm.getelementptr %out[%tidx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv, %tp <alignment = 1> : vector<32xi8>, !llvm.ptr
        } else {
          scf.for %j = %z to %width step %one : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zero, %p : i8, !llvm.ptr
          }
        }
      }
    }
    scf.for %i = %z to %rows step %one : i64 {
      %mp = llvm.getelementptr %mapping[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %m = llvm.load %mp : !llvm.ptr -> i32
      %row = arith.extui %m : i32 to i64
      %dest = arith.muli %row, %width : i64
      %token = arith.divui %i, %k : i64
      %src = arith.muli %token, %width : i64
      scf.if %wide {
        scf.for %j = %z to %tail_start step %vwidth : i64 {
          %ix = arith.addi %src, %j : i64
          %ox = arith.addi %dest, %j : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<32xi8>
          llvm.store %v, %po <alignment = 1> : vector<32xi8>, !llvm.ptr
        }
        %six = arith.addi %src, %tail_start : i64
        %sox = arith.addi %dest, %tail_start : i64
        %spx = llvm.getelementptr %x[%six] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %spo = llvm.getelementptr %out[%sox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %sv = llvm.load %spx <alignment = 1> : !llvm.ptr -> vector<32xi8>
        llvm.store %sv, %spo <alignment = 1> : vector<32xi8>, !llvm.ptr
      } else {
        scf.for %j = %z to %width step %one : i64 {
          %ix = arith.addi %src, %j : i64
          %ox = arith.addi %dest, %j : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px : !llvm.ptr -> i8
          llvm.store %v, %po : i8, !llvm.ptr
        }
      }
    }
    return %z : i64
  }
}
