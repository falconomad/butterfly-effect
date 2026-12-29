#!/usr/bin/env bash
# After the daily run: saves what the hourly run needs in the branch engine-state of this public repo.
# The branch holds one commit only, so it does not grow. See docs/hourly.md.
#
#   scripts/publish_seed.sh [DATA]
set -euo pipefail

cd "$(dirname "$0")/.."
DATA=${1:-${KAIBO_INTEL_DATA:-/home/user/kgi-data/live}}
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT

PYTHONPATH=src .venv/bin/python -m globalintel.seed pack "$DATA" "$OUT/state"
cd "$OUT/state"
# Vercel must not build this branch.
mkdir -p dashboard
echo '{"git": {"deploymentEnabled": false}}' > dashboard/vercel.json
cp dashboard/vercel.json vercel.json
cat > README.md <<'TEXT'
State for the hourly news run of Kaibo Intel. Made by a program and replaced each day. See docs/hourly.md on
the branch main. News metadata: The GDELT Project, https://www.gdeltproject.org
TEXT
git init --quiet --initial-branch=engine-state
git add -A
git -c user.name="$(git -C "$OLDPWD" config user.name || echo kaibo-intel)" \
    -c user.email="$(git -C "$OLDPWD" config user.email || echo kaibo-intel@users.noreply.github.com)" \
    commit --quiet -m "State for the hourly run, $(date -u +%FT%TZ)"
git push --quiet --force "$(git -C "$OLDPWD" remote get-url origin)" engine-state
echo "The state for the hourly run was sent."
