#!/usr/bin/env bash
# Build the database from the three Excel workbooks, using Python.
#
# Usage:  bash baseball-app/import_excel.sh [NEW_DATABASE_FILE]
#
# The workbooks are expected one folder above this script (the top of the repository).
# If yours are somewhere else:  WORKBOOKS=/path/to/folder bash baseball-app/import_excel.sh
#
# On Windows, run this from Git Bash (the .gitattributes file keeps its line endings Unix-style).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
books="${WORKBOOKS:-$here/..}"
db="${1:-my_baseball.db}"

python=""
for name in python3 python; do
    if command -v "$name" >/dev/null 2>&1 && "$name" -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        python="$name"
        break
    fi
done
if [ -z "$python" ]; then
    echo "Python 3.8 or newer is needed: https://www.python.org/downloads/" >&2
    exit 1
fi

"$python" -I "$here/build_from_excel.py" "$db" \
    "$books/ASA Season 5 Stats (ERA+).xlsx" \
    "$books/ASA S4 Stat Sheet and Box Scores.xlsx" \
    "$books/ASA ML S1 Stat Sheet.xlsx"

echo
echo "Open it with:  $python \"$here/baseball.py\" \"$db\""
