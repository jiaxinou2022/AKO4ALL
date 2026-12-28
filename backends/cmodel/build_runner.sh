#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cm=${AKO_CMODEL_ROOT:-"$root/../RA_Cmodel-ra-hl28-systemc-fast-v1.0.0/ra_cmodel"}
out=${AKO_CMODEL_BUILD:-"$root/runs/cmodel-build/build"}
# The source archive has no SoC gitlink. No Python-driven RTL fixture tests.
cmake -S "$cm/model" -B "$out" -G Ninja -DCMAKE_BUILD_TYPE=Release \
 -DCMAKE_PROJECT_ra_single_core_INCLUDE="$here/attach.cmake" \
 -DCMAKE_DISABLE_FIND_PACKAGE_Python3=ON -DBUILD_TESTING=OFF \
 -DVECTOR_CMODEL_WARNINGS_AS_ERRORS=OFF -DMATRIX_CMODEL_WARNINGS_AS_ERRORS=OFF
cmake --build "$out" --target ako-ra-runner -j "${AKO_BUILD_JOBS:-5}"
