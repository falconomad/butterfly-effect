#!/usr/bin/env bash
# The whole daily job, for cron. No reader and no AI is needed. See docs/daily-job.md.
#
#   scripts/daily.sh [DATA] [SHARED]
#
# DATA: the working folder. SHARED: where the state is saved. Without SHARED nothing is loaded or saved.
# Settings from the environment: BUTTERFLY_DATA, BUTTERFLY_SHARED, BUTTERFLY_PULL=1 (update the code
# first), BUTTERFLY_PRICES=DIR (saved price answers to add, see docs/markets.md).
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
DATA=${1:-${BUTTERFLY_DATA:-/home/user/kgi-data/live}}
SHARED=${2:-${BUTTERFLY_SHARED:-}}

say() { echo "$(date -u +%FT%TZ)  $*"; }

# Optional steps. One that fails is named and does not stop the run.
if [ "${BUTTERFLY_PULL:-0}" = 1 ]; then
    git pull --ff-only || say "warning: the code was not updated"
fi
if [ ! -x .venv/bin/python ]; then
    uv sync || { say "error: the program could not be installed"; exit 1; }
fi
command -v tesseract >/dev/null || say "note: no tesseract, so lists that are pictures stay unread"
command -v pdftotext >/dev/null || say "note: no pdftotext, so lists in PDF files stay unread"

run() { PYTHONPATH=src .venv/bin/python -m "globalintel.$1" "${@:2}"; }

# Never start from an empty state: that would lose the history of the events.
if [ -n "$SHARED" ]; then
    run pipeline unpack --data "$DATA" --shared "$SHARED" || {
        say "error: the saved state was not loaded, nothing was changed"; exit 1; }
elif [ ! -e "$DATA/engine.db" ]; then
    say "error: there is no state in $DATA"; exit 1
fi

if [ -n "${BUTTERFLY_PRICES:-}" ] && compgen -G "$BUTTERFLY_PRICES/*.json" >/dev/null; then
    run prices_daily ingest "$BUTTERFLY_PRICES"/*.json \
        --out "$(dirname "$DATA")/prices_live/daily.parquet" || say "warning: the prices were not added"
fi

run pipeline daily --data "$DATA"
code=$?
say "the daily run ended with code $code"
[ "$code" = 3 ] && exit 3    # another run is going on: do not save its half-done work

if [ -n "$SHARED" ]; then
    run pipeline pack --data "$DATA" --shared "$SHARED" || {
        say "error: the state was not saved"; exit 1; }
fi
exit "$code"
