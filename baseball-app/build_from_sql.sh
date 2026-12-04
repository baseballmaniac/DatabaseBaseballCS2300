#!/usr/bin/env bash
# Build the database from asa_baseball.sql, using the sqlite3 program (no Excel files needed).
#
# Usage:  bash baseball-app/build_from_sql.sh [NEW_DATABASE_FILE]
#
# On Windows, run this from Git Bash (the .gitattributes file keeps its line endings Unix-style).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
sql="$here/../asa_baseball.sql"
db="${1:-my_baseball.db}"

if ! command -v sqlite3 >/dev/null 2>&1; then
    echo "The sqlite3 program is needed: https://www.sqlite.org/download.html" >&2
    exit 1
fi
if [ ! -f "$sql" ]; then
    echo "Not found: $sql" >&2
    exit 1
fi
if [ -e "$db" ]; then
    echo "$db already exists. Choose a new file name." >&2
    exit 1
fi

# -bail stops at the first error; a half-built database is removed
if ! sqlite3 -bail "$db" < "$sql"; then
    rm -f "$db"
    exit 1
fi

echo "Built $db: $(sqlite3 "$db" 'SELECT COUNT(*) FROM Game') games, $(sqlite3 "$db" 'SELECT COUNT(*) FROM Player') players."
echo "Open it with:  python3 \"$here/baseball.py\" \"$db\""
