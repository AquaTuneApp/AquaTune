#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
test "$#" -eq 1 || { echo "Pass a Spotifast 0.18.0 source directory" >&2; exit 2; }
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
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$root/build/native-target}"
cargo build --release --locked
install -m755 "$CARGO_TARGET_DIR/release/spotifast" "$root/dist/spotifast"
install -m644 LICENSE "$root/dist/LICENSE.spotifast"
printf 'Built %s\n' "$root/dist/spotifast"
