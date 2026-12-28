module {
  func.func @ako_kernel(%x: !llvm.ptr, %mapping: !llvm.ptr, %experts: !llvm.ptr, %out: !llvm.ptr, %n: i64, %k: i64, %width: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %three = arith.constant 3 : i64
    %sixteen = arith.constant 16 : i64
    %zero = arith.constant 0 : i8
    %null = arith.constant 0 : i32
    %zv = llvm.mlir.zero : vector<16xi8>
    %nvec = arith.divui %width, %sixteen : i64
    %vbytes = arith.muli %nvec, %sixteen : i64
    %rows = arith.muli %n, %k : i64
    %capacity = arith.addi %rows, %three : i64
    %wvec = arith.subi %width, %sixteen : i64
    %wide = arith.cmpi sge, %width, %sixteen : i64
    scf.for %i = %z to %capacity step %one : i64 {
      %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %e = llvm.load %ep : !llvm.ptr -> i32
      %pad = arith.cmpi slt, %e, %null : i32
      scf.if %pad {
        %base = arith.muli %i, %width : i64
        scf.for %j = %z to %vbytes step %sixteen : i64 {
          %idx = arith.addi %base, %j : i64
          %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv, %p <alignment = 1> : vector<16xi8>, !llvm.ptr
        }
        scf.if %wide {
          %idx = arith.addi %base, %wvec : i64
          %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv, %p <alignment = 1> : vector<16xi8>, !llvm.ptr
        } else {
          scf.for %j = %z to %width step %one : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zero, %p : i8, !llvm.ptr
          }
        }
      }
    }
    scf.for %t = %z to %n step %one : i64 {
      %src = arith.muli %t, %width : i64
      %tk = arith.muli %t, %k : i64
      scf.for %j = %z to %k step %one : i64 {
        %i = arith.addi %tk, %j : i64
        %mp = llvm.getelementptr %mapping[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %m = llvm.load %mp : !llvm.ptr -> i32
        %row = arith.extui %m : i32 to i64
        %dest = arith.muli %row, %width : i64
        scf.for %jj = %z to %vbytes step %sixteen : i64 {
          %ix = arith.addi %src, %jj : i64
          %ox = arith.addi %dest, %jj : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<16xi8>
          llvm.store %v, %po <alignment = 1> : vector<16xi8>, !llvm.ptr
        }
        scf.if %wide {
          %ix = arith.addi %src, %wvec : i64
          %ox = arith.addi %dest, %wvec : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<16xi8>
          llvm.store %v, %po <alignment = 1> : vector<16xi8>, !llvm.ptr
        } else {
          scf.for %jj = %z to %width step %one : i64 {
            %ix = arith.addi %src, %jj : i64
            %ox = arith.addi %dest, %jj : i64
            %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %v = llvm.load %px : !llvm.ptr -> i8
            llvm.store %v, %po : i8, !llvm.ptr
          }
        }
      }
    }
    return %z : i64
  }
}
