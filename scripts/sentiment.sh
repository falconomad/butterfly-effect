#!/usr/bin/env bash
# The market sentiment run, on its own. It needs nothing from the engine's run. See docs/sentiment.md.
#
#   scripts/sentiment.sh [HOME_FOLDER] [SHARED_FOLDER]
#
# HOME_FOLDER: its database and files. SHARED_FOLDER: where the database is saved. Without it nothing is
# loaded or saved. The share price comparison is made only when KAIBO_INTEL_SENTIMENT_PRICES names a table.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
PLACE=${1:-/home/user/kgi-data/sentiment}
SHARED=${2:-}

say() { echo "$(date -u +%FT%TZ)  sentiment: $*"; }
run() { PYTHONPATH=src .venv/bin/python -m globalintel.sentiment --home "$PLACE" "$@"; }

if [ ! -x .venv/bin/python ]; then
    uv sync --extra reader || { say "error: the program could not be installed"; exit 1; }
fi

# The model of tone is too large for the repo. study/sentiment/prepare_model.py makes it again.
export KAIBO_INTEL_TONE=${KAIBO_INTEL_TONE:-$(dirname "$PLACE")/models/tone}
KEPT=$(dirname "${SHARED:-/none}")/kaibo-intel-data/models/tone
if [ ! -s "$KAIBO_INTEL_TONE/model.onnx" ] && [ -s "$KEPT/model.onnx.part-0" ]; then
    # In parts, because the shared folder takes no file over 500 MB.
    mkdir -p "$KAIBO_INTEL_TONE" && cp "$KEPT"/{tokenizer,about}.json "$KAIBO_INTEL_TONE/" &&
        cat "$KEPT"/model.onnx.part-? > "$KAIBO_INTEL_TONE/model.onnx.new" &&
        grep -q "$(sha256sum "$KAIBO_INTEL_TONE/model.onnx.new" | cut -d' ' -f1)" "$KAIBO_INTEL_TONE/about.json" &&
        mv "$KAIBO_INTEL_TONE/model.onnx.new" "$KAIBO_INTEL_TONE/model.onnx" || say "warning: the saved model of tone is damaged"
fi
[ -s "$KAIBO_INTEL_TONE/model.onnx" ] || say "note: no model of tone, so new headlines wait and the old figures stay"

if [ -n "$SHARED" ] && compgen -G "$SHARED/sentiment-*.json" >/dev/null; then
    run load --shared "$SHARED" || { say "error: the saved database was not loaded, nothing was changed"; exit 1; }
fi

run daily ${KAIBO_INTEL_SENTIMENT_PRICES:+--prices "$KAIBO_INTEL_SENTIMENT_PRICES"}
code=$?
say "ended with code $code"
[ "$code" = 3 ] && exit 3    # another run is going on

if [ -n "$SHARED" ]; then    # also after a part that failed: what was read is worth keeping
    run save --shared "$SHARED" || { say "error: the database was not saved"; exit 1; }
fi
exit "$code"
