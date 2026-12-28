Buddy 0.1.7 verified loop syntax for i64 bounds, i64 induction and i64 state.
The iter_args initializer binds SSA values without types. Put the induction
type after the result tuple. If omitted, the induction variable defaults
to index. Renaming the induction variable does not fix this type mismatch.

```mlir
%result = scf.for %i = %z to %n step %one iter_args(%acc = %z) -> (i64) : i64 {
  %next = arith.addi %acc, %i : i64
  scf.yield %next : i64
}
```

Without carried state use scf.for %i = %z to %n step %one : i64 { ... }.
See mlir_idioms for scf.while and arith.cmpi. Run codegen precheck before timing.
