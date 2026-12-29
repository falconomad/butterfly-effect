#!/usr/bin/env bash
# The whole daily job, for cron. No reader and no AI is needed. See docs/daily-job.md.
#
#   scripts/daily.sh [DATA] [SHARED]
#
# DATA: the working folder. SHARED: where the state is saved. Without SHARED nothing is loaded or saved.
# Settings from the environment: KAIBO_INTEL_DATA, KAIBO_INTEL_SHARED, KAIBO_INTEL_PULL=1 (update the code
# first), KAIBO_INTEL_PRICES=DIR (saved price answers to add, see docs/markets.md).
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
DATA=${1:-${KAIBO_INTEL_DATA:-/home/user/kgi-data/live}}
SHARED=${2:-${KAIBO_INTEL_SHARED:-}}

say() { echo "$(date -u +%FT%TZ)  $*"; }

# Optional steps. One that fails is named and does not stop the run.
if [ "${KAIBO_INTEL_PULL:-0}" = 1 ]; then
    git pull --ff-only || say "warning: the code was not updated"
fi
if [ ! -x .venv/bin/python ]; then
    uv sync || { say "error: the program could not be installed"; exit 1; }
fi
command -v tesseract >/dev/null || say "note: no tesseract, so lists that are pictures stay unread"
command -v pdftotext >/dev/null || say "note: no pdftotext, so lists in PDF files stay unread"

# The model of meaning (docs/reader.md) is too large for the repo. Without it the reader works as before.
export KAIBO_INTEL_MEANING=${KAIBO_INTEL_MEANING:-$(dirname "$DATA")/models/meaning}
KEPT=$(dirname "${SHARED:-/none}")/kaibo-intel-data/models/meaning
if [ ! -s "$KAIBO_INTEL_MEANING/model.onnx" ] && [ -s "$KEPT/model.onnx" ]; then
    mkdir -p "$KAIBO_INTEL_MEANING" && cp "$KEPT"/* "$KAIBO_INTEL_MEANING/" || rm -f "$KAIBO_INTEL_MEANING/model.onnx"
fi
[ -s "$KAIBO_INTEL_MEANING/model.onnx" ] || say "note: no model of meaning, so the reader works without it"

run() { PYTHONPATH=src .venv/bin/python -m "globalintel.$1" "${@:2}"; }

# Never start from an empty state: that would lose the history of the events.
if [ -n "$SHARED" ]; then
    run pipeline unpack --data "$DATA" --shared "$SHARED" || {
        say "error: the saved state was not loaded, nothing was changed"; exit 1; }
elif [ ! -e "$DATA/engine.db" ]; then
    say "error: there is no state in $DATA"; exit 1
fi

if [ -n "${KAIBO_INTEL_PRICES:-}" ] && compgen -G "$KAIBO_INTEL_PRICES/*.json" >/dev/null; then
    run prices_daily ingest "$KAIBO_INTEL_PRICES"/*.json \
        --out "$(dirname "$DATA")/prices_live/daily.parquet" || say "warning: the prices were not added"
fi

# Market sentiment is a module of its own (docs/sentiment.md). It runs first, so that the page finds its
# files. Whatever happens in it, the engine's run goes on and its result does not change.
timeout 3600 scripts/sentiment.sh "$(dirname "$DATA")/sentiment" "${SHARED:+$(dirname "$SHARED")/kaibo-intel-sentiment}" ||
    say "warning: the sentiment run had a problem, see above. The engine's run goes on"

run pipeline daily --data "$DATA"
code=$?
say "the daily run ended with code $code"
[ "$code" = 3 ] && exit 3    # another run is going on: do not save its half-done work

if [ -n "$SHARED" ]; then
    run pipeline pack --data "$DATA" --shared "$SHARED" || {
        say "error: the state was not saved"; exit 1; }
fi
exit "$code"
