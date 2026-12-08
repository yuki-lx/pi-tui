#!/bin/sh
# Bootstrap the autotools build system for Pi TUI Lab.
# After this, the normal sequence is: ./configure && make && make check
set -eu

srcdir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$srcdir"

for tool in autoreconf autoconf automake libtoolize; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "error: $tool is required (install autoconf, automake and libtool)" >&2
        exit 1
    fi
done

mkdir -p build-aux m4

echo "Bootstrapping Pi TUI Lab with autoreconf..."
autoreconf --install --force --verbose

cat <<'BOOT'

Bootstrap complete.  Next steps:
  ./configure
  make
  make check
  ./pi-tui

Or install it:
  make install
  pi-tui
BOOT
