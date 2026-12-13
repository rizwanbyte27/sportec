#!/usr/bin/env bash
# Secret scan (P7-04): looks for leaked passwords and keys in the whole git history.
#
#   scripts/secret_scan.sh path/to/gitleaks
#
# 1. Self-test: plants one made-up secret of each kind in a temporary folder and stops if
#    any of them is missed, or if the output shows one. A broken rule fails here instead
#    of quietly reporting "no leaks".
# 2. Scans every commit, because deleting a secret later leaves it in the old ones.
#
# Values are always hidden (--redact): CI logs of a public repository are public.
# Runs in CI and in Git Bash. Rules and allowed test values: .gitleaks.toml.
set -euo pipefail

gitleaks="${1:?Usage: secret_scan.sh path/to/gitleaks}"
repo="$(cd "$(dirname "$0")/.." && pwd)"
config="$repo/.gitleaks.toml"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Every fake is put together from two halves, so this file holds none for the scan to find.
plant() { printf '%s%s\n' "$2" "$3" > "$work/$1"; }
plant database-url-with-password 'DATABASE_URL=postgresql://owner:' 'Zk3vQ9tLx2Rb7mWd@ep-fake-1.ap-southeast-1.aws.neon.tech/neondb'
plant neon-password 'the password is npg' '_Zk3vQ9tLx2Rb'
plant django-secret-key 'DJANGO_SECRET_KEY=' 'q7(x!m2@v9#k4$w8%r1^t6&y3*u5-e0_a=s+dfghj'
plant github-pat 'token: ghp' '_Zk3vQ9tLx2Rb7mWdHs5Yf8Jn4Pc6Ta1Ge0Uo'
plant private-key '-----BEGIN PGP PRIVATE' ' KEY BLOCK-----
lQdGBGk3vQ9tLx2Rb7mWdHs5Yf8Jn4Pc6Ta1Ge0UoZk3vQ9tLx2Rb7mWdHs5Yf8J
n4Pc6Ta1Ge0UoZk3vQ9tLx2Rb7mWdHs5Yf8Jn4Pc6Ta1Ge0UoZk3vQ9tLx2Rb7mW
-----END PGP PRIVATE KEY BLOCK-----'

echo "1/2 Self-test: can the scanner still see each kind of secret?"
kinds="$(ls "$work")"
for kind in $kinds; do
  if out="$("$gitleaks" dir "$work/$kind" --config "$config" --redact --no-banner --no-color --verbose 2>&1)"; then
    echo "FAIL: the scanner missed a made-up $kind. Fix .gitleaks.toml before trusting it." >&2
    exit 1
  fi
  if ! grep -qE "^RuleID: +$kind\$" <<< "$out"; then
    echo "FAIL: the rule $kind did not fire (or the scanner could not run)." >&2
    exit 1
  fi
  if grep -qE 'Zk3vQ9tL|q7\(x!m2' <<< "$out"; then
    echo "FAIL: the scanner's output shows the secret it found ($kind)." >&2
    exit 1
  fi
done
echo "    $(wc -w <<< "$kinds" | tr -d ' ') kinds caught, values hidden."

echo "2/2 Scanning every commit"
if [ "$(git -C "$repo" rev-parse --is-shallow-repository)" != "false" ]; then
  echo "FAIL: this copy has only part of the history (CI needs fetch-depth: 0)." >&2
  exit 1
fi
if ! "$gitleaks" git "$repo" --config "$config" --redact --no-banner --no-color --verbose; then
  echo "FAIL: a secret may have leaked. Replace it where it is used FIRST (Neon, Vercel," >&2
  echo "Sentry...): it is public once pushed, and deleting the commit does not undo that." >&2
  echo "What to do: docs/runbooks/secrets-and-updates.md" >&2
  exit 1
fi
echo "PASS: no secrets in the history."
