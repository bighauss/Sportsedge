#!/usr/bin/env bash
# N2 forward enrollment, one window (PREREG_n2_forward.md, E1-E3). PAPER / 0u / NON_COUNTED.
# usage: run_n2_enroll.sh DATA_DIR CAPTURE.csv RECEIPT.json OUT_DIR
#   DATA_DIR holds nflstats/ nflv/games.csv nflinj/ p1src/ snaps/players.csv (local, never committed).
# The WalrusQuant audit is OPTIONAL: if its download fails, enrollment runs without it (never blocks or delays).
set -uo pipefail
N=$(cd "$(dirname "$0")" && pwd)
S=$1; CAP=$2; RC=$3; OUT=$4
W=$S/wq/$(date -u +%Y%m%dT%H%M%SZ); mkdir -p "$W"
B=${WQ_BASE:-https://github.com/WalrusQuant/sportsleader-data/releases/download}
WQ=()
# Hard total budget for the optional audit download (owner review #57 c7447756217): enrollment never waits on it.
# Use a prefetched set (WQ_PREFETCH dir, < 12 h old) if present; otherwise one attempt, WQ_BUDGET seconds total.
P=${WQ_PREFETCH:-}
if [ -n "$P" ] && [ -s "$P/manifest.json" ] && [ -s "$P/nfl_injuries.parquet" ] && [ -s "$P/nfl_depth_charts.parquet" ] &&
   [ -n "$(find "$P/manifest.json" -mmin -720 2>/dev/null)" ]; then
  W=$P
elif timeout "${WQ_BUDGET:-25}" bash -c '
    curl -sfL --max-time 20 -o "$1/manifest.json" "$2/manifest/manifest.json" &&
    curl -sfL --max-time 20 -o "$1/nfl_injuries.parquet" "$2/nfl_injuries/2026.parquet" &&
    curl -sfL --max-time 20 -o "$1/nfl_depth_charts.parquet" "$2/nfl_depth_charts/2026.parquet"' _ "$W" "$B"; then
  :
else
  W=
fi
if [ -n "$W" ]; then
  WQ=(--wq-injuries "$W/nfl_injuries.parquet" --wq-depth "$W/nfl_depth_charts.parquet" --wq-manifest "$W/manifest.json")
  echo "wq audit files: $W ($(date -u +%FT%TZ))"
else
  echo "WQ_UNAVAILABLE_WITHIN_BUDGET: enrolling WITHOUT the optional audit" >&2
fi
cd "$S" || exit 2
exec python3 -I "$N/n2_enroll.py" enroll --stats-dir nflstats --games nflv/games.csv --inj-dir nflinj \
  --p1 p1src/props_model.py --pricer p1src/empirical_ratio_pricer.py --depth nflinj/depth_charts_2026.csv \
  --params-n1 "$N/results/n1_params_fit_2018_2024.json" --params "$N/results/n2_params_fit_2025.json" \
  --manifest "$N/results/n2_frozen_manifest.json" --players snaps/players.csv \
  --capture "$CAP" --receipt "$RC" --out-dir "$OUT" "${WQ[@]}"
