#!/usr/bin/env bash
# The news part of the daily job, for each hour: news, events, scores, page. No share prices, no AI service.
# It needs the state that scripts/publish_seed.sh saved. See docs/hourly.md.
#
#   scripts/hourly.sh DATA SEED
set -euo pipefail

cd "$(dirname "$0")/.."
DATA=$1
SEED=$2
export KAIBO_INTEL_MEANING=${KAIBO_INTEL_MEANING:-$(dirname "$DATA")/models/meaning}

say() { echo "$(date -u +%FT%TZ)  $*"; }
run() { say "$*"; PYTHONPATH=src .venv/bin/python -m "globalintel.$1" "${@:2}" --data "$DATA" | tail -c 1500; }

if [ ! -e "$DATA/engine.db" ]; then
    PYTHONPATH=src .venv/bin/python -m globalintel.seed unpack "$SEED" "$DATA"
fi
[ -s "$KAIBO_INTEL_MEANING/model.onnx" ] || say "note: no model of meaning, so the reader works without it"
run events collect
run events build
run scorecard build
run freshness
run network_page
