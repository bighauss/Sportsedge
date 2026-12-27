"""One past date through the board runner without hindsight, then graded and compared. PAPER / 0u, research lane.

python cbb_replay.py --raw DIR --harvest HARVEST.jsonl.gz --date 2026-12-08 --captured-utc ... --out PRIVATE_DIR [--compare ROWS.parquet]

cbb_refresh.py --before DATE makes the inputs. DraftKings rows (dk.join: last capture before tip) become one board
per capture round, run at a clock one minute after that round's last capture. All output holds prices: private.
--compare reads board.py's private holdout rows and prints how far the runner's numbers are from them.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.cbb_possession_sim.adapter import ENGINE, M, name_id  # noqa: E402
from research.cbb_possession_sim import cbb_refresh, cbb_results  # noqa: E402
from sportsedge.sim.price_board import market_name  # noqa: E402
from sportsedge.validation import forecast_grade as G, forecast_log as L, forecast_report as R  # noqa: E402
from tools import run_sim_board as RUN  # noqa: E402

FIELDS = ["sport", "home", "away", "dk_event_id", "market", "period", "team", "player", "line", "price_a", "price_b", "tip_utc", "captured_utc"]


def board_rows(d):
    """dk.join rows -> board rows under DraftKings' own team names, side A = the schedule's home team or the Over."""
    out = []
    for r in d.itertuples():
        away, home = M.dk._split(r.game)
        if not r.same_side:
            away, home = home, away
        num = lambda x: "" if pd.isna(x) else f"{x:g}"
        out.append({"sport": "CBB", "home": home, "away": away, "dk_event_id": str(r.game_id), "market": r.market, "period": r.period,
                    "team": {"HOME": home, "AWAY": away}.get(r.subject, "") if "Team Total" in r.market else "",
                    "player": r.player if r.player_key else "", "line": num(r.line) if r.market != "Moneyline" else "",
                    "price_a": num(r.price_a), "price_b": num(r.price_b),
                    "tip_utc": r.tip.isoformat(), "captured_utc": r.capture.isoformat()})
    for r in out:                                      # DraftKings' one-sided "N+" ladders
        if r["player"] and not r["price_b"]:
            r["market"] = market_name(r["market"]) + "_at_least"
    return out


def as_csv(rows):
    f = io.StringIO()
    w = csv.DictWriter(f, FIELDS)
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode()


def replay(raw, d, inputs, out, *, season, captured_utc, n=10_000):
    """d: dk.join rows of one date. Returns the receipts, grading counts and forecast rows with the one-source answer."""
    log, receipts = out / "log.sqlite3", []
    for i, (_, z) in enumerate(d.groupby(d.capture.dt.floor("h"))):
        board = as_csv(board_rows(z))
        (out / f"board_{i}.csv").write_bytes(board)
        now = (z.capture.max() + pd.Timedelta(minutes=1)).to_pydatetime()
        done = RUN.run(RUN.load_board("CBB", board), sport="CBB", engine=ENGINE, book="DraftKings", log=log, n=n, inputs=inputs, now=now)
        (out / f"card_{i}.txt").write_text(done["card"])
        receipts.append(done["receipt"])
    doc, missing = cbb_results.build(raw, season, cbb_results.log_events(L.read(log)), captured_utc)
    (out / "results_espn.json").write_text(json.dumps(doc) + "\n")
    source = G.load_results(out / "results_espn.json")
    graded = G.grade(log, [source])
    rows = [f for _, f in L.read(log) if f["kind"] == "FORECAST"]
    for f in rows:
        r, why = G._settle(f, source)
        f["one_source"], f["value"] = (why, None) if r is None else (r.result, r.graded_value)
    (out / "report.txt").write_text(R.text(R.report(L.read(log))))
    return receipts, graded, missing, pd.DataFrame(rows)


def compare(f, old):
    """The runner's side A against board.py's holdout rows: probability gaps and settlement agreement."""
    a = f[f.side_index == 0].copy()
    a["m"], a["l"] = a.market.str.replace("_at_least", ""), a.line.fillna(0.)
    o = old.assign(event_id=old.game_id.astype(str), l=old.line.where(old.market != "Moneyline", 0.).fillna(0.), player_id=[name_id(x) if x else None for x in old.player_key],
                   m=[("ALT_" if m.startswith("Alt") else "") + "TT_" + s if "Team Total" in m else market_name(m) for m, s in zip(old.market, old.subject)])
    key = ["event_id", "m", "period", "l", "player_id"]
    j = a.merge(o[key + ["p_model", "won", "price_a"]], on=key, suffixes=("", "_old"))
    j["gap"] = j.p_model - j.p_model_old
    out = {"rows": len(a), "matched": len(j)}
    for k, z in j.groupby(np.where(j.player_id.notna(), "players", "teams")):
        s = z[z.one_source.isin(["W", "L"])]
        out[k] = {"n": len(z), "mean_gap": round(z.gap.mean(), 4), "rms_gap": round(float(np.sqrt((z.gap ** 2).mean())), 4), "max_gap": round(z.gap.abs().max(), 4),
                  "same_price": int((z.price == z.price_a).sum()), "graded": len(s), "same_result": int(((s.one_source == "W") == s.won).sum())}
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("raw", "harvest", "date", "captured-utc", "out"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--season", type=int, default=2027)
    p.add_argument("--n", type=int, default=10_000)
    p.add_argument("--compare")
    a = p.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(mode=0o700)
    cbb_refresh.refresh(a.raw, out / "inputs", a.season, a.date)
    s = pd.read_parquet(Path(a.raw) / f"mbb_schedule_{a.season}.parquet")
    d, _ = M.dk.join(M.dk.read(a.harvest), s)
    d = d[d.tip.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d") == a.date]
    receipts, graded, missing, f = replay(a.raw, d, out / "inputs", out, season=a.season, captured_utc=a.captured_utc, n=a.n)
    f.drop(columns="selection_identity").to_parquet(out / "forecasts_PRIVATE.parquet")
    doc = {"date": a.date, "boards": [{k: r[k] for k in ("denominator", "counts", "reasons")} | {"events": len(r["events"]), "log": r["log"]} for r in receipts],
           "graded": graded, "results_missing": missing, "one_source": f.one_source.value_counts().to_dict()}
    if a.compare:
        doc["compare"] = compare(f, pd.read_parquet(a.compare))
    (out / "summary.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc))
