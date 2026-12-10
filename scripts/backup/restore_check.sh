#!/usr/bin/env bash
# Practice restore (P9-01): prove a nightly backup can be brought back, complete.
#
#   RESTORE_DATABASE_URL=postgres://USER:PASS@localhost:5432/sportec_restore_check \
#     scripts/backup/restore_check.sh ~/Downloads/sportec-20261210-2030.tar.gpg
#
# 1. Decrypts the backup with your GPG private key (gpg asks for its passphrase).
# 2. Empties the scratch database and restores the dump into it.
# 3. Counts every table again and compares with the counts saved at backup time.
# 4. Runs `manage.py check_scores` against the restored data.
# 5. Empties the scratch database again: it held real student data. KEEP_RESTORE=1 keeps it
#    to look around, and then empty it yourself (DROP SCHEMA public CASCADE).
#
# Runs in Git Bash on Windows or any Unix shell. It refuses any database that is not on
# this computer or whose name lacks "restore", so it can never touch production.
set -euo pipefail

backup="${1:?Usage: restore_check.sh path/to/sportec-YYYYMMDD-HHMM.tar.gpg}"
url="${RESTORE_DATABASE_URL:?Set RESTORE_DATABASE_URL to an empty local scratch database}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"

case "$url" in
  *@localhost[:/]* | *@127.0.0.1[:/]*) ;;
  *) echo "Refusing: RESTORE_DATABASE_URL must point at localhost, never a hosted database." >&2; exit 2 ;;
esac
case "${url##*/}" in
  *restore*) ;;
  *) echo "Refusing: the scratch database's name must contain 'restore'." >&2; exit 2 ;;
esac

work="$(mktemp -d)"
cleanup() {
  rm -rf "$work"
  if [ "${KEEP_RESTORE:-}" != "1" ]; then
    psql "$url" --no-psqlrc --quiet -c "DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;" > /dev/null 2>&1 \
      && echo "Scratch database emptied (it held real student data)."
  fi
}
trap cleanup EXIT

echo "1/4 Decrypting $(basename "$backup")"
gpg --quiet --decrypt --output "$work/backup.tar" "$backup"
tar -C "$work" -xf "$work/backup.tar"

echo "2/4 Restoring into ${url##*/} (its public schema is replaced)"
psql "$url" --no-psqlrc --quiet --set ON_ERROR_STOP=1 \
  -c "DROP SCHEMA IF EXISTS public CASCADE;" > /dev/null  # the dump recreates it
pg_restore --dbname="$url" --no-owner --no-privileges --exit-on-error "$work/sportec.dump"

echo "3/4 Comparing row counts with the backup's own"
psql "$url" --no-psqlrc --quiet --tuples-only --no-align --field-separator=$'\t' \
  --set ON_ERROR_STOP=1 -f "$here/row_counts.sql" > "$work/restored.tsv"
if diff --strip-trailing-cr "$work/row_counts.tsv" "$work/restored.tsv" > "$work/diff.txt"; then
  echo "    $(wc -l < "$work/restored.tsv" | tr -d ' ') tables, every count matches."
else
  echo "FAIL: restored counts differ from the backup's:" >&2
  cat "$work/diff.txt" >&2
  exit 1
fi

echo "4/4 Checking scores against their events"
python="$repo/.venv/Scripts/python.exe"
[ -x "$python" ] || python="$repo/.venv/bin/python"
(cd "$repo" && DATABASE_URL="$url" "$python" manage.py check_scores)

echo "PASS: the backup restores completely."
