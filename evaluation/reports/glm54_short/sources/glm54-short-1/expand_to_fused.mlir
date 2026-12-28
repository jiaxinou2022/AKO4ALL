module {
  func.func @ako_kernel(%x: !llvm.ptr, %mapping: !llvm.ptr, %experts: !llvm.ptr, %out: !llvm.ptr, %n: i64, %k: i64, %width: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %three = arith.constant 3 : i64
    %sixteen = arith.constant 16 : i64
    %thirtytwo = arith.constant 32 : i64
    %zero = arith.constant 0 : i8
    %zv16 = llvm.mlir.zero : vector<16xi8>
    %zv32 = llvm.mlir.zero : vector<32xi8>
    %rows = arith.muli %n, %k : i64
    %capacity = arith.addi %rows, %three : i64
    %w32 = arith.subi %width, %thirtytwo : i64
    %w16 = arith.subi %width, %sixteen : i64
    %ge32 = arith.cmpi sge, %width, %thirtytwo : i64
    %ge16 = arith.cmpi sge, %width, %sixteen : i64
    %sixtyfour = arith.constant 64 : i64
    %le64 = arith.cmpi sle, %width, %sixtyfour : i64
    scf.for %i = %z to %capacity step %one : i64 {
      %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
      %e = llvm.load %ep : !llvm.ptr -> i32
      %null = arith.constant 0 : i32
      %pad = arith.cmpi slt, %e, %null : i32
      scf.if %pad {
        %base = arith.muli %i, %width : i64
        scf.if %ge32 {
          %idxl = arith.addi %base, %w32 : i64
          %pl = llvm.getelementptr %out[%idxl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv32, %pl <alignment = 1> : vector<32xi8>, !llvm.ptr
          scf.if %le64 {
            %p0 = llvm.getelementptr %out[%base] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv32, %p0 <alignment = 1> : vector<32xi8>, !llvm.ptr
          } else {
            scf.for %j = %z to %w32 step %thirtytwo : i64 {
              %idx = arith.addi %base, %j : i64
              %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
              llvm.store %zv32, %p <alignment = 1> : vector<32xi8>, !llvm.ptr
            }
          }
        } else {
          scf.if %ge16 {
            %p0 = llvm.getelementptr %out[%base] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv16, %p0 <alignment = 1> : vector<16xi8>, !llvm.ptr
            %idxl = arith.addi %base, %w16 : i64
            %pl = llvm.getelementptr %out[%idxl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv16, %pl <alignment = 1> : vector<16xi8>, !llvm.ptr
          } else {
            scf.for %j = %z to %width step %one : i64 {
              %idx = arith.addi %base, %j : i64
              %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
              llvm.store %zero, %p : i8, !llvm.ptr
            }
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
      scf.if %ge32 {
        %ixl = arith.addi %src, %w32 : i64
        %oxl = arith.addi %dest, %w32 : i64
        %pxl = llvm.getelementptr %x[%ixl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %pol = llvm.getelementptr %out[%oxl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %vl = llvm.load %pxl <alignment = 1> : !llvm.ptr -> vector<32xi8>
        llvm.store %vl, %pol <alignment = 1> : vector<32xi8>, !llvm.ptr
        scf.if %le64 {
          %px0 = llvm.getelementptr %x[%src] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po0 = llvm.getelementptr %out[%dest] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v0 = llvm.load %px0 <alignment = 1> : !llvm.ptr -> vector<32xi8>
          llvm.store %v0, %po0 <alignment = 1> : vector<32xi8>, !llvm.ptr
        } else {
          scf.for %j = %z to %w32 step %thirtytwo : i64 {
          %ix = arith.addi %src, %j : i64
          %ox = arith.addi %dest, %j : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<32xi8>
          llvm.store %v, %po <alignment = 1> : vector<32xi8>, !llvm.ptr
          }
        }
      } else {
        scf.if %ge16 {
          %px0 = llvm.getelementptr %x[%src] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po0 = llvm.getelementptr %out[%dest] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v0 = llvm.load %px0 <alignment = 1> : !llvm.ptr -> vector<16xi8>
          llvm.store %v0, %po0 <alignment = 1> : vector<16xi8>, !llvm.ptr
          %ixl = arith.addi %src, %w16 : i64
          %oxl = arith.addi %dest, %w16 : i64
          %pxl = llvm.getelementptr %x[%ixl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %pol = llvm.getelementptr %out[%oxl] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %vl = llvm.load %pxl <alignment = 1> : !llvm.ptr -> vector<16xi8>
          llvm.store %vl, %pol <alignment = 1> : vector<16xi8>, !llvm.ptr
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
    }
    return %z : i64
  }
}
