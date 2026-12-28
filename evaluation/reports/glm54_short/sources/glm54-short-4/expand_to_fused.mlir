module {
  func.func @ako_kernel(%x: !llvm.ptr, %mapping: !llvm.ptr, %experts: !llvm.ptr, %out: !llvm.ptr, %n: i64, %k: i64, %width: i64) -> i64 {
    %z = arith.constant 0 : i64
    %one = arith.constant 1 : i64
    %three = arith.constant 3 : i64
    %sixteen = arith.constant 16 : i64
    %thirtytwo = arith.constant 32 : i64
    %zero = arith.constant 0 : i8
    %null = arith.constant 0 : i32
    %zv16 = llvm.mlir.zero : vector<16xi8>
    %zv32 = llvm.mlir.zero : vector<32xi8>
    %ge32 = arith.cmpi sge, %width, %thirtytwo : i64
    %ge16 = arith.cmpi sge, %width, %sixteen : i64
    %tail32 = arith.subi %width, %thirtytwo : i64
    %tail16 = arith.subi %width, %sixteen : i64
    %rows = arith.muli %n, %k : i64
    %capacity = arith.addi %rows, %three : i64
    scf.if %ge32 {
      scf.for %i = %z to %capacity step %one : i64 {
        %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %e = llvm.load %ep : !llvm.ptr -> i32
        %pad = arith.cmpi slt, %e, %null : i32
        scf.if %pad {
          %base = arith.muli %i, %width : i64
          scf.for %j = %z to %tail32 step %thirtytwo : i64 {
            %idx = arith.addi %base, %j : i64
            %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv32, %p <alignment = 1> : vector<32xi8>, !llvm.ptr
          }
          %bt = arith.addi %base, %tail32 : i64
          %pt = llvm.getelementptr %out[%bt] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          llvm.store %zv32, %pt <alignment = 1> : vector<32xi8>, !llvm.ptr
        }
      }
      scf.for %i = %z to %rows step %one : i64 {
        %mp = llvm.getelementptr %mapping[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
        %m = llvm.load %mp : !llvm.ptr -> i32
        %row = arith.extui %m : i32 to i64
        %dest = arith.muli %row, %width : i64
        %token = arith.divui %i, %k : i64
        %src = arith.muli %token, %width : i64
        scf.for %j = %z to %tail32 step %thirtytwo : i64 {
          %ix = arith.addi %src, %j : i64
          %ox = arith.addi %dest, %j : i64
          %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<32xi8>
          llvm.store %v, %po <alignment = 1> : vector<32xi8>, !llvm.ptr
        }
        %sx = arith.addi %src, %tail32 : i64
        %dx = arith.addi %dest, %tail32 : i64
        %pxt = llvm.getelementptr %x[%sx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %pot = llvm.getelementptr %out[%dx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
        %vt = llvm.load %pxt <alignment = 1> : !llvm.ptr -> vector<32xi8>
        llvm.store %vt, %pot <alignment = 1> : vector<32xi8>, !llvm.ptr
      }
    } else {
      scf.if %ge16 {
        scf.for %i = %z to %capacity step %one : i64 {
          %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %e = llvm.load %ep : !llvm.ptr -> i32
          %pad = arith.cmpi slt, %e, %null : i32
          scf.if %pad {
            %base = arith.muli %i, %width : i64
            scf.for %j = %z to %tail16 step %sixteen : i64 {
              %idx = arith.addi %base, %j : i64
              %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
              llvm.store %zv16, %p <alignment = 1> : vector<16xi8>, !llvm.ptr
            }
            %bt = arith.addi %base, %tail16 : i64
            %pt = llvm.getelementptr %out[%bt] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            llvm.store %zv16, %pt <alignment = 1> : vector<16xi8>, !llvm.ptr
          }
        }
        scf.for %i = %z to %rows step %one : i64 {
          %mp = llvm.getelementptr %mapping[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %m = llvm.load %mp : !llvm.ptr -> i32
          %row = arith.extui %m : i32 to i64
          %dest = arith.muli %row, %width : i64
          %token = arith.divui %i, %k : i64
          %src = arith.muli %token, %width : i64
          scf.for %j = %z to %tail16 step %sixteen : i64 {
            %ix = arith.addi %src, %j : i64
            %ox = arith.addi %dest, %j : i64
            %px = llvm.getelementptr %x[%ix] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %po = llvm.getelementptr %out[%ox] : (!llvm.ptr, i64) -> !llvm.ptr, i8
            %v = llvm.load %px <alignment = 1> : !llvm.ptr -> vector<16xi8>
            llvm.store %v, %po <alignment = 1> : vector<16xi8>, !llvm.ptr
          }
          %sx = arith.addi %src, %tail16 : i64
          %dx = arith.addi %dest, %tail16 : i64
          %pxt = llvm.getelementptr %x[%sx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %pot = llvm.getelementptr %out[%dx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
          %vt = llvm.load %pxt <alignment = 1> : !llvm.ptr -> vector<16xi8>
          llvm.store %vt, %pot <alignment = 1> : vector<16xi8>, !llvm.ptr
        }
      } else {
        scf.for %i = %z to %capacity step %one : i64 {
          %ep = llvm.getelementptr %experts[%i] : (!llvm.ptr, i64) -> !llvm.ptr, i32
          %e = llvm.load %ep : !llvm.ptr -> i32
          %pad = arith.cmpi slt, %e, %null : i32
          scf.if %pad {
            %base = arith.muli %i, %width : i64
            scf.for %j = %z to %width step %one : i64 {
              %idx = arith.addi %base, %j : i64
              %p = llvm.getelementptr %out[%idx] : (!llvm.ptr, i64) -> !llvm.ptr, i8
              llvm.store %zero, %p : i8, !llvm.ptr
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
