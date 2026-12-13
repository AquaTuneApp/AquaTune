#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
case "$#:${2:-}" in
1:|2:windows|2:linux) ;;
*) echo "Usage: build.sh /path/to/spotifast-0.18.0 [linux|windows]" >&2; exit 2 ;;
esac
upstream=$1
rev=fbda30df6d7420b8bb07d1541c69455cc2005bdd
test "$(git -C "$upstream" rev-parse HEAD)" = "$rev" || {
    echo "Expected Spotifast v0.18.0 at $rev" >&2
    exit 1
}
mkdir -p "$root/build" "$root/dist"
work=$(mktemp -d "$root/build/spotifast.XXXXXXXX")
git -C "$upstream" archive --output="$work/source.tar" HEAD
tar -xf "$work/source.tar" -C "$work"
cd "$work"
export GIT_CEILING_DIRECTORIES="$root/build"
git apply --unidiff-zero --check "$root/integrations/spotifast/0.18.0.patch"
git apply --unidiff-zero "$root/integrations/spotifast/0.18.0.patch"
grep -q -F "aquatune::page(app, ui)" src/ui/mod.rs || { echo "Missing page hook" >&2; exit 1; }
cp "$root/integrations/spotifast/aquatune.rs" "$root/packaging/aquatune.png" src/ui/
# Release builds must not embed the builder's home directory in panic locations.
if test -z "${CARGO_ENCODED_RUSTFLAGS:-}"; then
    unit=$(printf '\037')
    existing=$(printf '%s' "${RUSTFLAGS:-}" | tr ' ' '\037')
    export CARGO_ENCODED_RUSTFLAGS="${existing:+$existing$unit}--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo${unit}--remap-path-prefix=$HOME=/builder"
fi
if test "${2:-}" = windows; then
    target=x86_64-pc-windows-gnu
    export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$root/build/native-win-target}"
    export CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER="${CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER:-x86_64-w64-mingw32-gcc}"
    printf '1 ICON "packaging/windows/spotifast.ico"\n' > spotifast.rc
    x86_64-w64-mingw32-windres spotifast.rc -O coff -o spotifast.o
    cargo rustc --bin spotifast --release --locked --target "$target" --no-default-features -- -C link-arg="$work/spotifast.o"
    name=spotifast.exe
    binary="$CARGO_TARGET_DIR/$target/release/$name"
else
    export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$root/build/native-target}"
    if test "${2:-}" = linux; then
        cargo build --release --locked --no-default-features
    else
        cargo build --release --locked
    fi
    name=spotifast
    binary="$CARGO_TARGET_DIR/release/$name"
fi
install -m755 "$binary" "$root/dist/$name"
install -m644 LICENSE "$root/dist/LICENSE.spotifast"
install -m644 packaging/icons/spotifast.svg "$root/dist/spotifast.svg"
mkdir -p "$root/dist/spotifast-notices"
install -m644 assets/icons/LICENSE.txt "$root/dist/spotifast-notices/Lucide-LICENSE.txt"
install -m644 assets/fonts/*-LICENSE.txt "$root/dist/spotifast-notices/"
if test "${2:-}" = windows; then
    python3 "$root/packaging/notices.py" "$root/dist/spotifast-notices/windows.txt" --filter-platform "$target" --no-default-features
else
    platform=$(rustc -vV | sed -n 's/^host: //p')
    if test "${2:-}" = linux; then set -- --no-default-features; else set --; fi
    python3 "$root/packaging/notices.py" "$root/dist/spotifast-notices/linux.txt" --filter-platform "$platform" "$@"
fi
printf 'Built %s\n' "$root/dist/$name"
