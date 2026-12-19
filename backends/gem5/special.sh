#!/usr/bin/env bash
# Fixed kernel slots. Guard builds relink the very same kernel objects.
here=$(dirname "$0")
set -euo pipefail
source scripts/env.sh
out=$AME_BUILD_DIR
common=$AME_GEM5_ROOT/example/common
mkdir -p "$out"
flags=(--target=riscv64-unknown-elf -march=rv64imafdc -mabi=lp64d -O2 -ffunction-sections -fdata-sections -ffreestanding
  -fno-builtin -fno-stack-protector -fno-pic -fno-pie -mcmodel=medany
  -fno-vectorize -fno-slp-vectorize -I"$common/include")
if [[ $1 != probe ]]; then clang "${flags[@]}" -c "$AME_DRIVER_SOURCE" -o "$out/driver.o"; fi
if [[ $1 != guard ]]; then
  kernels=("$1")
  if [[ $1 == probe ]]; then kernels=("$2"); fi
  if [[ $1 == moe ]]; then kernels=(get_fused_mapping expand_to_fused); fi
  features=+m,+a,+f,+d,+c,+xame,+xame-gem5
  objects=()
  for k in "${kernels[@]}"; do
    buddy-opt "$AME_KERNEL_SOURCE_DIR/$k.mlir" --lower-ame -o "$out/$k.ame-lowered.mlir"
    buddy-opt "$out/$k.ame-lowered.mlir" --convert-scf-to-cf \
      --convert-cf-to-llvm --convert-arith-to-llvm --convert-func-to-llvm \
      --reconcile-unrealized-casts -o "$out/$k.llvm.mlir"
    buddy-translate --buddy-to-llvmir "$out/$k.llvm.mlir" -o "$out/$k.ll"
    for kind in asm obj; do
      if [[ $1 == probe && $kind == obj ]]; then continue; fi
      if [[ $kind == asm && -f "$out/$k.s" && $1 != probe ]]; then continue; fi
      suffix=s
      [[ $kind == asm ]] || suffix=o
      buddy-llc "$out/$k.ll" -mtriple=riscv64 -mattr="$features" \
        -align-all-functions=6 -align-loops=16 -target-abi=lp64d -code-model=medium \
        -verify-machineinstrs -filetype="$kind" -o "$out/$k.$suffix"
    done
    objects+=("$out/$k.o")
  done
  if [[ $1 == probe ]]; then exit 0; fi
  sed 's/".option norvc\\n"/".option norvc\\n" ".balign 16\\n"/' "$common/runtime.c" > "$out/runtime.c"
  clang "${flags[@]}" -c "$out/runtime.c" -o "$out/runtime.o"
  clang "${flags[@]}" -c "$common/crt0.S" -o "$out/crt0.o"
  base=$out
else
  base=$2
  shift 2
  objects=("$@")
fi
ld.lld -m elf64lriscv -static --gc-sections --no-relax -T "$here/aligned.ld" \
  "$base/crt0.o" "$base/runtime.o" "$out/driver.o" "${objects[@]}" -o "$out/$AME_ELF"

if [[ $1 == moe ]]; then
  llvm-objdump -d --mattr="$features" "$out/$AME_ELF" > "$out/moe_ame.dis"
  python3 kernels/moe/check_codegen.py "$out" "$AME_KERNEL_SOURCE_DIR"
fi
