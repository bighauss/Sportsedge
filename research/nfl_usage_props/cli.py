"""U1 projections for one NFL week. PAPER / 0u / NOT_ON_CARD.

python research/nfl_usage_props/cli.py --wh WAREHOUSE --season 2026 --week 15 \
    --freeze-utc 2026-12-13T03:00:00Z --lines lines.csv --out out.csv [--params params.json]

--lines: CSV with at least player,team,market,line (the P2S-1 capture columns are accepted and
passed through: game, over_price, under_price, capture_time_ct, book). Prices do not enter projections; capture aliases are copied to the renderer fields.
Without --lines, every projected player of the week's teams is written with means only.
Conflicting aliases and explicitly non-DK quoted rows are held.
Only player-games with (season, week) strictly before the target week enter the model, and every
table is read with warehouse.as_of(freeze_utc). Output carries DK prices if the input did: keep it private.
"""
import argparse
import csv
import json
import math
import os
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import usage_props as U  # noqa: E402

OUT_EXTRA = ["status", "u1_market", "u1_mean", "p_over", "p_under", "p_push", "tgt_share", "carry_share",
             "att_share", "rz_carry_share", "rz_tgt_share", "snap_share", "team_pass_att", "team_carries",
             "model_status"]


def norm(name):
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = s.replace(".", "").replace("'", "").replace("-", " ")
    for suf in (" jr", " sr", " iii", " ii", " iv"):
        if s.endswith(suf):
            s = s[: -len(suf)]
    return " ".join(s.split())


def team_code(t):
    t = str(t).strip().upper()
    return U.TEAM_ALIAS.get(t, t)


def engine_before(rows, season, week, params):
    tk = U.key(season, week)
    e = U.Engine(params)
    for wk in U.by_week([r for r in rows if U.key(r["season"], r["week"]) < tk]):
        e.update(wk)
    return e


def _capture_price_handoff(row):
    """Copy documented P2S capture aliases without changing original quote fields."""
    aliases = (("over_price", "price_over"), ("under_price", "price_under"))
    text = lambda key: str(row.get(key) if row.get(key) is not None else "").strip()
    if any(text(a) and text(b) and text(a) != text(b) for a, b in aliases):
        return "PRICE_ALIAS_CONFLICT"
    if (any(text(k) for pair in aliases for k in pair)
            and text("book") and text("book").upper() != "DK"):
        return "BOOK_NOT_DK"
    for source, canonical in aliases:
        if not text(canonical) and source in row:
            row[canonical] = row[source]
    return "PROJECTED"


def price_rows(e, lines, params):
    idx = {}
    for pid, m in e.meta.items():
        idx.setdefault((norm(m["name"]), m["team"]), []).append(pid)
    out = []
    for row in lines:
        r = dict(row)
        mk = U.market_of(r.get("market", ""))
        r["u1_market"], r["model_status"] = mk or "", U.STATUS
        team = team_code(r.get("team", ""))
        cands = idx.get((norm(r.get("player", "")), team), [])
        if mk is None:
            r["status"] = "NO_MODEL: unknown market"
        elif mk in U.NO_MODEL:
            r["status"] = U.NO_MODEL[mk]
        elif len(cands) != 1:
            r["status"] = "NO_PLAYER" if not cands else "AMBIGUOUS_PLAYER"
        else:
            m, f = e.project(cands[0], team)
            try:
                line = float(r["line"])
                if not math.isfinite(line):
                    raise ValueError("BAD_LINE")
            except (KeyError, TypeError, ValueError):
                r["status"] = "BAD_LINE"
                out.append(r); continue
            try:
                po, pp = U.prob_over(mk, m, line, params)
            except U.NoData as exc:
                r["status"] = "NO_MODEL: " + str(exc)
                out.append(r); continue
            r.update({"status": "PROJECTED", "u1_mean": round(U.mean_of(mk, m), 3),
                      "p_over": round(po, 5), "p_under": round(max(0.0, 1 - po - pp), 5), "p_push": round(pp, 5)})
            r.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in f.items() if k in OUT_EXTRA})
            r["status"] = _capture_price_handoff(r)
        out.append(r)
    return out


def all_players(e, teams, params):
    out = []
    for pid, meta in sorted(e.meta.items()):
        if meta["team"] not in teams or meta["pos"] not in ("QB", "RB", "WR", "TE", "FB"):
            continue
        m, f = e.project(pid)
        row = {"player": meta["name"], "team": meta["team"], "player_id": pid, "status": "PROJECTED",
               "model_status": U.STATUS}
        for mk in U.MARKETS:
            row[mk] = round(U.mean_of(mk, m), 3)
        row["p_anytime_td"] = round(U.prob_over("anytime_td", m, 0.5, params)[0], 5)
        row["p_2plus_td"] = round(U.prob_over("td_2plus", m, 1.5, params)[0], 5)
        row.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in f.items() if k in OUT_EXTRA})
        out.append(row)
    return out


def write_csv(path, rows):
    cols = []
    for r in rows:
        cols += [c for c in r if c not in cols]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    Path(path).chmod(0o600)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--wh", required=True)
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--freeze-utc", required=True)
    mode = a.add_mutually_exclusive_group()
    mode.add_argument("--lines")
    mode.add_argument("--availability-bundle", type=Path, help="private official receipt bundle; write audit JSON only")
    a.add_argument("--out", required=True)
    a.add_argument("--params", default=str(HERE / "params.json"))
    x = a.parse_args(argv)
    params = json.loads(Path(x.params).read_text())
    rows = U.load_warehouse(x.wh, x.freeze_utc, range(2019, x.season + 1))
    e = engine_before(rows, x.season, x.week, params)
    if x.lines:
        out = price_rows(e, list(csv.DictReader(open(x.lines))), params)
    else:
        sched = U.load_schedule(x.wh, x.freeze_utc)
        teams = {t for g in sched if g["season"] == str(x.season) and g["week"] == str(x.week)
                 for t in (g["away_team"], g["home_team"])}
        out = all_players(e, teams, params)
    if x.availability_bundle:
        sys.path.insert(0, str(HERE.parents[1] / "tools"))
        from nfl_private_inactive_fixture import u1_availability
        bundle = x.availability_bundle
        receipts = json.loads((bundle / "receipts.json").read_text())
        report = u1_availability(out, **receipts, asof_utc=x.freeze_utc, target_week=(x.season, x.week),
                                 schedule_raw=(bundle / "schedule.csv").read_bytes(),
                                 official_raw=(bundle / "inactives.html").read_bytes(),
                                 roster_raw=(bundle / "roster.csv").read_bytes())
        with os.fdopen(os.open(x.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(report, f, sort_keys=True)
            f.write("\n")
        print(json.dumps({"status": report["status"], "counts": report["counts"]}, sort_keys=True))
        return 0
    write_csv(x.out, out)
    print(json.dumps({"rows": len(out), "status": U.STATUS,
                      "by_status": {s: sum(1 for r in out if r["status"] == s) for s in {r["status"] for r in out}}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
