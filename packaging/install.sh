#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
native=false
case "$#" in
0) ;;
2) test "$1" = "--spotifast" || exit 2
    native=true
    integrations/spotifast/build.sh "$2" ;;
*) echo "Usage: packaging/install.sh [--spotifast /path/to/v0.18.0]" >&2; exit 2 ;;
esac
python3 build.py
prefix="$HOME/.local"
bin="$prefix/bin"
share="$prefix/share"
mkdir -p "$bin" "$share/applications" "$share/icons/hicolor/scalable/apps" "$share/icons/hicolor/64x64/apps"
if "$native"; then
    if test -e "$bin/spotifast" && ! cmp -s "$bin/spotifast" dist/spotifast; then
        echo "Existing $bin/spotifast differs. Native build is in dist/spotifast. Existing executable kept." >&2
        exit 1
    fi
    python3 -m pip install --only-binary=:all: --target "$share/aquatune/python" quickjs-ng==0.18.0.2
    install -Dm644 dist/LICENSE.spotifast "$share/licenses/spotifast/LICENSE"
    install -m755 dist/spotifast "$bin/spotifast"
fi
install -m755 dist/aquatune-0.1.0.pyz "$bin/aquatune"
install -m644 packaging/aquatune.svg "$share/icons/hicolor/scalable/apps/"
install -m644 packaging/aquatune.png "$share/icons/hicolor/64x64/apps/"
if test -x "$bin/spotifast"; then
    python3 - "$share/applications/aquatune.desktop" "$bin" <<'PY'
from pathlib import Path
import sys
target, directory = sys.argv[1:]
text=Path("packaging/aquatune.desktop").read_text()
safe=directory.replace("%","%%").replace("\\","\\\\").replace('"','\\"')
Path(target).write_text(text.replace("Exec=aquatune open",f'Exec="{safe}/aquatune" --spotifast-bin "{safe}/spotifast" open'))
PY
    if command -v update-desktop-database >/dev/null; then
        update-desktop-database "$share/applications"
    fi
fi
"$bin/aquatune" status
"$bin/aquatune" setup || echo 'Check Spotify and retry with aquatune setup.' >&2
