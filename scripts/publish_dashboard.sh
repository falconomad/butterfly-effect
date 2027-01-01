#!/usr/bin/env bash
# Puts the network page of the last run into dashboard/ and pushes it. Vercel then updates the public page.
#
#   scripts/publish_dashboard.sh [DATA]
#
# The page holds scores, reasons and headlines. It must never hold prices or keys: this repo is public.
set -euo pipefail

cd "$(dirname "$0")/.."
DATA=${1:-${KAIBO_INTEL_DATA:-/home/user/kgi-data/live}}
FROM="$DATA/out/network"

[ -s "$FROM/index.html" ] && [ -s "$FROM/start.json" ] && [ -d "$FROM/cards" ] || {
    echo "error: there is no finished page in $FROM"; exit 1; }
[ "$(git branch --show-current)" = main ] || { echo "error: this is not the main branch"; exit 1; }

git pull --ff-only --quiet
rm -rf dashboard/cards dashboard/signals.json
[ -s "$FROM/sentiment/overview.json" ] && rm -rf dashboard/sentiment    # an hourly run has none: keep the old
for made in firms measures; do    # the page of a news run has no measures: keep the old
    if [ -d "$FROM/$made" ]; then rm -rf "dashboard/$made"; fi
done
mkdir -p dashboard
cp -r "$FROM/." dashboard/
git add -A dashboard
if git diff --cached --quiet -- dashboard; then
    echo "The public page is up to date."
    exit 0
fi
git commit --quiet -m "Dashboard of $(date -u +%F)" -- dashboard
for _ in 1 2 3; do    # someone else may have pushed in between
    git push --quiet origin main && break
    git pull --rebase --quiet origin main
done
[ -z "$(git log origin/main..main --oneline)" ] || { echo "error: the page was not sent"; exit 1; }
echo "The public page was sent: $(git log -1 --format=%h)"
