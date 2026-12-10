#!/bin/sh
# SPDX-License-Identifier: LGPL-2.1-or-later
# Build only the GUI with an existing matching Buildroot SDK, never a card image.
set -eu
if [ "$#" -ne 3 ]; then
    echo "Usage: $0 /absolute/path/to/SDK/host /absolute/path/to/official-update.tar.gz /absolute/path/to/output-dir" >&2
    exit 2
fi
sdk=$1
baseline=$2
out=$3
case "$sdk:$baseline:$out" in /*:/*:/*) ;; *) echo 'All arguments must be absolute paths' >&2; exit 2 ;; esac
model=${MODEL:-x6100}
case "$model" in x6100|x6200) ;; *) echo 'MODEL must be x6100 or x6200' >&2; exit 2 ;; esac
src=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
command -v cmake >/dev/null 2>&1 || { echo 'Missing host dependency: cmake' >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo 'Missing host dependency: python3' >&2; exit 1; }
toolchain="$sdk/share/buildroot/toolchainfile.cmake"
[ -f "$toolchain" ] || { echo 'Missing matching Buildroot SDK/toolchain; no package generated' >&2; exit 1; }
[ -f "$baseline" ] || { echo 'Missing official baseline bundle' >&2; exit 1; }
# The source archive has no .git; retain the official source base in the receipt.
head=8b190f0fbf87e5d01cba636324728458fd04e181
if [ -d "$src/.git" ]; then head=$(git -C "$src" rev-parse HEAD); fi
# Use a clean build folder; do not overwrite a package or a previous build accidentally.
[ ! -e "$out" ] || { echo 'Output directory already exists; choose a fresh path' >&2; exit 1; }
mkdir -p "$out"
export PATH="$sdk/bin:$PATH"
# Preserve the RADE/FreeDV component enabled in the official v0.3.14 build.
cc=""
for candidate in "$sdk"/bin/arm*-gcc; do
    [ -x "$candidate" ] && { cc=$candidate; break; }
done
[ -n "$cc" ] || { echo 'Missing ARM GCC in SDK' >&2; exit 1; }
rade_prefix=$(CC="$cc" bash "$src/tools/rade/build.sh")
cmake -S "$src" -B "$out/build" \
    -DCMAKE_TOOLCHAIN_FILE="$toolchain" -DCMAKE_BUILD_TYPE=Release \
    -DHW_BACKEND="$model" -DRADE_PREFIX="$rade_prefix" -DCMAKE_SKIP_RPATH=ON -DLV_CONF_BUILD_DISABLE_EXAMPLES=ON -DLV_CONF_BUILD_DISABLE_DEMOS=ON
cmake --build "$out/build" --target x6100_gui --parallel "${KIWI_BUILD_JOBS:-2}"
python3 "$src/tools/kiwi/partial_update.py" \
    --model "$model" --gui "$out/build/src/x6100_gui" --official-bundle "$baseline" \
    --out "$out/OpenX6X00-$model-v0.3.14-kiwi4.1.1-update.tar.gz"
cp "$src/tools/kiwi/install_partial.py" "$out/install_partial.py"
printf '%s\n' "Source base: $head" "Model: $model" 'No image, kernel or base firmware included' > "$out/BUILD-INFO.txt"
sha256sum "$out/OpenX6X00-$model-v0.3.14-kiwi4.1.1-update.tar.gz" > "$out/SHA256SUMS"
echo "Built partial update in $out; not tested on radio hardware"
