module {
  func.func @ako_kernel(%x: !llvm.ptr, %mapping: !llvm.ptr, %experts: !llvm.ptr, %out: !llvm.ptr, %n: i64, %k: i64, %width: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %three = arith.constant 3 : i64
    %sixteen = arith.constant 16 : i64
    %thirty2 = arith.constant 32 : i64
    %zero = arith.constant 0 : i8
    %zv = llvm.mlir.zero : vector<16xi8>
    %zv32 = llvm.mlir.zero : vector<32xi8>
    %nvec = arith.divui %width, %sixteen : i64
    %vbytes = arith.muli %nvec, %sixteen : i64
    %hasVec = arith.cmpi sgt, %nvec, %z : i64
    %hasVec32 = arith.cmpi sge, %width, %thirty2 : i64
    %nvec32 = arith.divui %width, %thirty2 : i64
    %vbytes32 = arith.muli %nvec32, %thirty2 : i64
    %rows = arith.muli %n, %k : i64
    %capacity = arith.addi %rows, %three : i64
    scf.for %i = %z to %capacity step %one : i64 {
      %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %e = llvm.load %ep : !llvm.ptr -> i32
      %null = arith.constant 0 : i32
      %pad = arith.cmpi slt, %e, %null : i32
      scf.if %pad {
        %base = arith.muli %i, %width : i64
        scf.if %hasVec32 {
          scf.for %j = %z to %vbytes32 step %thirty2 : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv32, %p <alignment = 1> : vector<32xi8>, !llvm.ptr
          }
          %tstart = arith.subi %base, %thirty2 : i64
          %tend = arith.addi %tstart, %width : i64
          %p = llvm.getelementptr %out[%tend] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv32, %p <alignment = 1> : vector<32xi8>, !llvm.ptr
        } else {
          scf.for %j = %z to %vbytes step %sixteen : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv, %p <alignment = 1> : vector<16xi8>, !llvm.ptr
          }
          scf.if %hasVec {
            %tstart = arith.subi %base, %sixteen : i64
            %tend = arith.addi %tstart, %width : i64
            %p = llvm.getelementptr %out[%tend] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv, %p <alignment = 1> : vector<16xi8>, !llvm.ptr
          } else {
            scf.for %j = %vbytes to %width step %one : i64 {
              %idx = arith.addi %base, %j : i64
              %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
              llvm.store %zero, %p : i8, !llvm.ptr
            }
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
        scf.if %hasVec32 {
          scf.for %jj = %z to %vbytes32 step %thirty2 : i64 {
            %ix = arith.addi %src, %jj : i64
            %ox = arith.addi %dest, %jj : i64
            %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<32xi8>
            llvm.store %v, %po <alignment = 1> : vector<32xi8>, !llvm.ptr
          }
          %sstart = arith.subi %src, %thirty2 : i64
          %send = arith.addi %sstart, %width : i64
          %dstart = arith.subi %dest, %thirty2 : i64
          %dend = arith.addi %dstart, %width : i64
          %px = llvm.getelementptr %x[%send] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%dend] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<32xi8>
          llvm.store %v, %po <alignment = 1> : vector<32xi8>, !llvm.ptr
        } else {
          scf.for %jj = %z to %vbytes step %sixteen : i64 {
            %ix = arith.addi %src, %jj : i64
            %ox = arith.addi %dest, %jj : i64
            %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<16xi8>
            llvm.store %v, %po <alignment = 1> : vector<16xi8>, !llvm.ptr
          }
          scf.if %hasVec {
            %sstart = arith.subi %src, %sixteen : i64
            %send = arith.addi %sstart, %width : i64
            %dstart = arith.subi %dest, %sixteen : i64
            %dend = arith.addi %dstart, %width : i64
            %px = llvm.getelementptr %x[%send] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %po = llvm.getelementptr %out[%dend] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<16xi8>
            llvm.store %v, %po <alignment = 1> : vector<16xi8>, !llvm.ptr
          } else {
            scf.for %jj = %vbytes to %width step %one : i64 {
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
    }
    return %z : i64
  }
}
