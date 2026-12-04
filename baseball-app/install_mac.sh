#!/usr/bin/env bash
# Installs what the baseball database project needs on a Mac: Python 3, SQLite and Git.
#
# Usage:  bash baseball-app/install_mac.sh
#
# macOS already includes SQLite. Anything missing is installed with Homebrew if you have it;
# otherwise Apple's command line tools are offered, which include Git and Python 3.
set -euo pipefail

if [ "$(uname -s)" != "Darwin" ]; then
    echo "This script is for macOS. Use install_linux.sh or install_windows.bat." >&2
    exit 1
fi

have() { command -v "$1" >/dev/null 2>&1; }
apple_tools() { xcode-select -p >/dev/null 2>&1; }
# Apple's own /usr/bin/python3 and /usr/bin/git only work once the command line tools are there.
real() {
    local path
    path="$(command -v "$1" || true)"
    [ -n "$path" ] && { [ "$path" != "/usr/bin/$1" ] || apple_tools; }
}
python_ok() {
    real python3 && python3 -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 8))' 2>/dev/null
}
ready() { python_ok && have sqlite3 && real git; }

if ready; then
    echo "Python, SQLite and Git are already installed."
elif have brew; then
    packages=()
    python_ok    || packages+=(python)
    have sqlite3 || packages+=(sqlite)
    real git     || packages+=(git)
    echo "Installing with Homebrew: ${packages[*]}"
    brew install "${packages[@]}"
    hash -r
elif ! apple_tools; then
    echo "Opening Apple's installer for the command line tools (Git and Python 3)."
    xcode-select --install
    echo "When that window says it has finished, run this script again."
    exit 0
fi

if ready; then
    echo "Ready. Next:  bash baseball-app/import_excel.sh excel.db"
else
    echo "Something is still missing (Python must be 3.8 or newer)." >&2
    echo "Install Homebrew from https://brew.sh and run this script again." >&2
    exit 1
fi
