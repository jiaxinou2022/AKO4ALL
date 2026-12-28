Use scf.for with i64 induction and direct llvm.getelementptr on each input.
Fixed vectors use LLVM pointer loads and stores with explicit alignment, e.g.
%v = llvm.load %p <alignment = 1> : !llvm.ptr -> vector<16xi8>
llvm.store %v, %q <alignment = 1> : vector<16xi8>, !llvm.ptr
No inline asm. Run precheck with codegen enabled before eval.

The comparison predicate ends with a comma: %ok = arith.cmpi sgt, %n, %z : i64
For a single carried value the initial type list needs parentheses. Verified with local Buddy:

```mlir
%result = scf.while (%iv = %z) : (i64) -> i64 {
  %go = arith.cmpi slt, %iv, %n : i64
  scf.condition(%go) %iv : i64
} do {
^bb0(%i: i64):
  %next = arith.addi %i, %one : i64
  scf.yield %next : i64
}
```
