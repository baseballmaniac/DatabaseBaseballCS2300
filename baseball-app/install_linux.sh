#!/usr/bin/env bash
# Installs what the baseball database project needs on Linux: Python 3, SQLite and Git.
#
# Usage:  bash baseball-app/install_linux.sh
#
# Works with apt (Ubuntu, Debian, Mint), dnf (Fedora) and pacman (Arch). Only what is missing is
# installed, and your package manager asks before it changes anything.
set -euo pipefail

python_ok() {
    command -v python3 >/dev/null 2>&1 &&
        python3 -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 8))' 2>/dev/null
}
have() { command -v "$1" >/dev/null 2>&1; }

if have apt-get; then
    manager=apt python_package=python3 sqlite_package=sqlite3
elif have dnf; then
    manager=dnf python_package=python3 sqlite_package=sqlite
elif have pacman; then
    manager=pacman python_package=python sqlite_package=sqlite
else
    echo "No apt, dnf or pacman here. Install Python 3.8 or newer, sqlite3 and git yourself." >&2
    exit 1
fi

packages=()
python_ok    || packages+=("$python_package")
have sqlite3 || packages+=("$sqlite_package")
have git     || packages+=(git)

if [ "${#packages[@]}" -eq 0 ]; then
    echo "Python, SQLite and Git are already installed."
else
    echo "Installing: ${packages[*]}"
    admin=""
    if [ "$(id -u)" -ne 0 ]; then admin="sudo"; fi   # installing needs administrator rights
    case "$manager" in
        apt)    $admin apt-get update
                $admin apt-get install "${packages[@]}" ;;
        dnf)    $admin dnf install "${packages[@]}" ;;
        pacman) $admin pacman -S --needed "${packages[@]}" ;;
    esac
fi

hash -r
if python_ok && have sqlite3 && have git; then
    echo "Ready. Next:  bash baseball-app/import_excel.sh excel.db"
else
    echo "Something is still missing (Python must be 3.8 or newer). See the messages above." >&2
    exit 1
fi
