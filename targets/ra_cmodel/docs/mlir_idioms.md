Use scf.for with i64 induction and direct llvm.getelementptr on each input.
Fixed vectors use LLVM pointer loads and stores with explicit alignment, e.g.
%v = llvm.load %p <alignment = 1> : !llvm.ptr -> vector<16xi8>
llvm.store %v, %q <alignment = 1> : vector<16xi8>, !llvm.ptr
No inline asm. Run precheck with codegen enabled before eval.
