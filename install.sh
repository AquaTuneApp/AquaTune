#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Keep this block intact so an interrupted pipe cannot start a partial install.
(
    set -eu
    url='https://github.com/AquaTuneApp/AquaTune/releases/download/v0.1.0-preview.1/install-aquatune.sh'
    sha256='2afb9fe7bb3e5b8d6b20c4a78ce7a96017b202ee6daadcd8474fe781157965b6'
    if [ "$(uname -s)" != Linux ] || [ "$(uname -m)" != x86_64 ]; then
        echo 'This AquaTune preview requires Linux x86-64.' >&2
        exit 1
    fi
    for tool in curl sha256sum mktemp python3; do
        command -v "$tool" >/dev/null || { echo "Install $tool before running AquaTune setup." >&2; exit 1; }
    done
    python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else "Install Python 3.10 or newer.")'
    temp=$(mktemp -d)
    trap 'rm -f -- "$temp/setup.sh"; rmdir -- "$temp"' EXIT
    trap 'exit 1' HUP INT TERM
    echo 'Downloading AquaTune for Linux with Marketplace...'
    curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
        --retry 2 --connect-timeout 20 --output "$temp/setup.sh" "$url"
    if ! (cd "$temp" && printf '%s  setup.sh\n' "$sha256" | sha256sum -c -); then
        echo 'AquaTune checksum mismatch. Nothing was installed.' >&2
        exit 1
    fi
    sh "$temp/setup.sh" </dev/null
)
