#!/bin/sh
# Informational flake8 run: every rule except the blocking set in .flake8.
#
#   scripts/flake8_advisory.sh [--python PYTHON] [REPORT_FILE]
#
# The full report goes to REPORT_FILE (default flake8-advisory.txt); only a
# summary (count per code and the files with most findings) is printed, so a
# CI log stays short. Always exits 0 unless flake8 itself cannot run.
set -eu

PYTHON=python3
if [ "${1:-}" = "--python" ]; then
    [ $# -ge 2 ] || { echo "--python needs a value" >&2; exit 2; }
    PYTHON="$2"; shift 2
fi
REPORT="${1:-flake8-advisory.txt}"

cd "$(dirname "$0")/.."

rm -f "$REPORT"  # flake8 appends to an existing output file
# --exit-zero keeps findings advisory; a crash of flake8 itself still fails.
"$PYTHON" -m flake8 pdfreader benchmarks setup.py doc/conf.py \
    --select=E,F,W,C90 --ignore=E121,E123,E126,E226,E24,E704,W503,W504 --exit-zero --format='%(code)s %(path)s:%(row)d' \
    --output-file="$REPORT"

echo "flake8 advisory report: $(wc -l < "$REPORT" | tr -d ' ') findings (full report: $REPORT)"
echo "By code:"
awk '{print $1}' "$REPORT" | sort | uniq -c | sort -rn | head -12 | sed 's/^/  /'
echo "Files with most findings:"
awk '{split($2, a, ":"); print a[1]}' "$REPORT" | sort | uniq -c | sort -rn | head -5 | sed 's/^/  /'
