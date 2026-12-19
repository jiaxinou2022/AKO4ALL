# Buddy MLIR 速查

只读字节，按 8 B 截断，余数另处理。无对齐保证时使用 alignment = 1。

```mlir
module {
  func.func @sum_words(%routes: !llvm.ptr, %n: index, %limit: i32) -> i64 {
    %len = arith.index_cast %n : index to i64
    %cap = arith.extui %limit : i32 to i64
    %end = arith.minui %len, %cap : i64
    %z = arith.constant 0 : i64
    %s = arith.constant 8 : i64
    %tail = arith.remui %end, %s : i64
    %full = arith.subi %end, %tail : i64
    %result:2 = scf.for %i = %z to %full step %s
        iter_args(%ptr = %routes, %sum = %z) -> (!llvm.ptr, i64) : i64 {
      %word = llvm.load %ptr <{alignment = 1 : i64}> : !llvm.ptr -> i64
      %advance = arith.addi %i, %s : i64
      %next = llvm.getelementptr %routes[%advance] : (!llvm.ptr, i64) -> !llvm.ptr, i8
      %total = arith.addi %sum, %word : i64
      scf.yield %next, %total : !llvm.ptr, i64
    }
    return %result#1 : i64
  }
}
```

iter_args、返回类型和 yield 逐个对应。先预检，再做目标机编译和边界验收。

```mlir
%end = scf.while (%i = %zero) : (i64) -> (i64) {
  %more = llvm.icmp "ne" %i, %n : i64
  scf.condition(%more) %i : i64
} do {
^bb0(%j: i64):
  %next = arith.addi %j, %one : i64
  scf.yield %next : i64
}
%tile = ame.mmov.m.a %cfg, %acc : (!m, !acc) -> !m
ame.mss.rm %tile, %out : (!m, !llvm.ptr) -> ()
```

<!-- GEP -->
保留基指针。先处理对齐前缀，在行内按字节偏移。
`%aligned = llvm.getelementptr %base[%lead_bytes] : (!llvm.ptr, i64) -> !llvm.ptr, i8`
<!-- GEP -->
