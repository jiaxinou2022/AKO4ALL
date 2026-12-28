#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
buddy=$1/toolchains/buddy-0.1.7/bin
llvm=$1/toolchains/llvm-24.0.0git-v0.1.7/bin
name=$2
"$buddy/buddy-opt" "../source/$name.mlir" --convert-vector-to-llvm --convert-scf-to-cf \
  --convert-cf-to-llvm --convert-arith-to-llvm --convert-func-to-llvm \
  --reconcile-unrealized-casts -o kernel.llvm.mlir
"$buddy/buddy-translate" --buddy-to-llvmir kernel.llvm.mlir -o kernel.ll
"$buddy/buddy-llc" kernel.ll -mtriple=riscv64 -mattr=+m,+a,+f,+d,+v,+zvl256b \
  -riscv-v-vector-bits-min=256 -target-abi=lp64 -code-model=medium \
  -verify-machineinstrs -filetype=obj -o "$name.o"
"$llvm/clang" --target=riscv64-unknown-elf -march=rv64im -mabi=lp64 -c "$here/driver.S" -o driver.o
ztt_obj=
if [ "$name" = "matmul" ]; then
  "$llvm/clang" --target=riscv64-unknown-elf -march=rv64im -mabi=lp64 -c "$here/ztt.S" -o ztt.o
  ztt_obj=ztt.o
fi
"$llvm/ld.lld" -m elf64lriscv -T "$here/link.ld" driver.o ${ztt_obj:-} "$name.o" -o kernel.elf
"$llvm/llvm-objdump" -d --mattr=+m,+v kernel.elf > ../kernel.dis
