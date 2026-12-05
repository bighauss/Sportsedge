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
if curl -sfL --retry 2 --max-time 60 -o "$W/manifest.json" "$B/manifest/manifest.json" &&
   curl -sfL --retry 2 --max-time 60 -o "$W/nfl_injuries.parquet" "$B/nfl_injuries/2026.parquet" &&
   curl -sfL --retry 2 --max-time 60 -o "$W/nfl_depth_charts.parquet" "$B/nfl_depth_charts/2026.parquet"; then
  WQ=(--wq-injuries "$W/nfl_injuries.parquet" --wq-depth "$W/nfl_depth_charts.parquet" --wq-manifest "$W/manifest.json")
  echo "wq audit files downloaded $(date -u +%FT%TZ) -> $W"
else
  echo "WQ_DOWNLOAD_FAILED: enrolling WITHOUT the optional audit" >&2
fi
cd "$S" || exit 2
exec python3 -I "$N/n2_enroll.py" enroll --stats-dir nflstats --games nflv/games.csv --inj-dir nflinj \
  --p1 p1src/props_model.py --pricer p1src/empirical_ratio_pricer.py --depth nflinj/depth_charts_2026.csv \
  --params-n1 "$N/results/n1_params_fit_2018_2024.json" --params "$N/results/n2_params_fit_2025.json" \
  --manifest "$N/results/n2_frozen_manifest.json" --players snaps/players.csv \
  --capture "$CAP" --receipt "$RC" --out-dir "$OUT" "${WQ[@]}"
