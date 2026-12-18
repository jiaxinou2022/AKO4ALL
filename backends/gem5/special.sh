#!/usr/bin/env bash
# Independent RMSNorm ABI or an instrumented relink of the original objects.
set -euo pipefail
source scripts/env.sh
out=$AME_BUILD_DIR
common=$AME_GEM5_ROOT/example/common
mkdir -p "$out"
flags=(--target=riscv64-unknown-elf -march=rv64imafdc -mabi=lp64d -O2 -ffunction-sections -fdata-sections -ffreestanding
  -fno-builtin -fno-stack-protector -fno-pic -fno-pie -mcmodel=medany
  -fno-vectorize -fno-slp-vectorize -I"$common/include")
clang "${flags[@]}" -c "$AME_DRIVER_SOURCE" -o "$out/driver.o"
if [[ $1 == rmsnorm ]]; then
  buddy-opt "$AME_KERNEL_SOURCE_DIR/rmsnorm.mlir" --convert-scf-to-cf \
    --convert-cf-to-llvm --convert-arith-to-llvm --convert-func-to-llvm \
    --reconcile-unrealized-casts -o "$out/kernel.mlir"
  buddy-translate --buddy-to-llvmir "$out/kernel.mlir" -o "$out/kernel.ll"
  for kind in asm obj; do
    suffix=s
    [[ $kind == asm ]] || suffix=o
    buddy-llc "$out/kernel.ll" -mtriple=riscv64 -mattr=+m,+a,+f,+d,+c \
      -target-abi=lp64d -code-model=medium -verify-machineinstrs -filetype="$kind" -o "$out/rmsnorm.$suffix"
  done
  sed 's/".option norvc\\n"/".option norvc\\n" ".balign 16\\n"/' "$common/runtime.c" > "$out/runtime.c"
  clang "${flags[@]}" -c "$out/runtime.c" -o "$out/runtime.o"
  clang "${flags[@]}" -c "$common/crt0.S" -o "$out/crt0.o"
  objects=("$out/rmsnorm.o")
  base=$out
else
  base=$2
  shift 2
  objects=("$@")
fi
ld.lld -m elf64lriscv -static --gc-sections --no-relax -T kernels/moe/link.ld \
  "$base/crt0.o" "$base/runtime.o" "$out/driver.o" "${objects[@]}" -o "$out/$AME_ELF"
