"""CP1 projections for one CBB slate. PAPER / 0u / NOT_ON_CARD.

python research/cbb_player_props/cp1_cli.py --data CAPTURE_DIR --cutoff-utc 2026-12-13T15:00:00Z \
    --freeze-utc 2026-12-13T15:00:00Z --lines lines.csv --out out.csv [--params params.json]

--lines: CSV with at least player,team,market,line (optional opponent; any other column, prices
included, passes through unread). Only player-games that tipped strictly before --cutoff-utc, from
capture files observed before --freeze-utc, enter the model. Rows whose team or opponent is on the
owner exclusion list get status OWNER_EXCLUDED and no numbers. Explicit opponents that do not match
any known team fail closed (NO_DATA: UNMATCHED_OPPONENT) instead of silently falling back to league
pace. Players who last played more than --max-stale-days (default 14) before --cutoff-utc fail
closed (NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_14D). Output with prices stays private (0600).
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cbb_props as C  # noqa: E402

STALE_PLAYER_DAYS = 14

OUT_EXTRA = ["status", "cp1_market", "cp1_mean", "p_over", "p_under", "p_push", "proj_minutes",
             "proj_pace", "opponent_pace_source", "model_status"]


def norm(name):
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = s.replace(".", "").replace("'", "").replace("-", " ")
    for suf in (" jr", " sr", " iii", " ii", " iv"):
        if s.endswith(suf):
            s = s[: -len(suf)]
    return " ".join(s.split())


def engine_before(rows, cutoff_utc, params):
    e = C.Engine(params)
    cutoff = C.utc(cutoff_utc)
    prior = [r for r in rows if C.utc(r["start"]) < cutoff]
    for _, day in C.by_day(prior):
        e.update(day)
    return e


def price_rows(e, lines, params, *, cutoff_utc=None, max_stale_days=STALE_PLAYER_DAYS):
    idx = {}
    for pid, s in e.pl.items():
        idx.setdefault((norm(s.get("name", "")), C.tnorm(s.get("team", ""))), []).append(pid)
    team_ids = {C.tnorm(s.get("team", "")): s["team_id"] for s in e.pl.values()}
    cutoff_dt = C.utc(cutoff_utc) if cutoff_utc is not None else None
    out = []
    for row in lines:
        r = dict(row)
        for k in OUT_EXTRA:
            r.setdefault(k, "")
        mk = C.market_of(r.get("market", ""))
        r["cp1_market"], r["model_status"] = mk or "", C.STATUS
        if C.excluded(r.get("team"), r.get("opponent")):
            r["status"] = "OWNER_EXCLUDED"
            out.append(r); continue
        if mk is None:
            r["status"] = "NO_MODEL: unknown market"
            out.append(r); continue
        if mk in C.NO_MODEL:
            r["status"] = C.NO_MODEL[mk]
            out.append(r); continue
        cands = idx.get((norm(r.get("player", "")), C.tnorm(r.get("team", ""))), [])
        if not cands:
            r["status"] = "NO_PLAYER"; out.append(r); continue
        if len(cands) > 1:
            r["status"] = "AMBIGUOUS_PLAYER"; out.append(r); continue
        pid = cands[0]
        if cutoff_dt is not None and max_stale_days is not None:
            last_start = e.pl[pid].get("last_start")
            if last_start is None or (cutoff_dt - C.utc(last_start)) > dt.timedelta(days=max_stale_days):
                r["status"] = f"NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_{int(max_stale_days)}D"
                out.append(r); continue
        raw_opp = (r.get("opponent") or "").strip()
        if raw_opp:
            opp = team_ids.get(C.tnorm(raw_opp), -1)
            if opp == -1:
                r["status"] = "NO_DATA: UNMATCHED_OPPONENT"
                out.append(r); continue
            opp_source = "TEAM_MATCHED"
        else:
            opp = -1
            opp_source = "LEAGUE_FALLBACK_NO_OPPONENT"
        try:
            pr = e.project(pid, opp)
        except C.NoData as exc:
            r["status"] = f"NO_DATA: {exc}"; out.append(r); continue
        r["proj_minutes"], r["proj_pace"] = round(pr["min"], 2), round(pr["pace"], 2)
        r["opponent_pace_source"] = opp_source
        if mk in C.BINARY:
            pdd, ptd = C.joint_binary(pr["mu"], params)
            r["p_over"] = round(pdd if mk == "double_double" else ptd, 4)
            r["p_under"] = round(1 - r["p_over"], 4)
            r["p_push"] = 0.0
            r["status"] = "PROJECTED"
            out.append(r); continue
        try:
            line = float(r.get("line", ""))
            if line < 0:
                raise ValueError
        except ValueError:
            r["status"] = "BAD_LINE"; out.append(r); continue
        mu = pr["mu"][mk]
        po, pu, pp = C.p_over(line, mu, params["r"][mk])
        r.update(cp1_mean=round(mu, 3), p_over=round(po, 4), p_under=round(pu, 4), p_push=round(pp, 4),
                 status="PROJECTED")
        out.append(r)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--cutoff-utc", required=True)
    ap.add_argument("--freeze-utc", required=True)
    ap.add_argument("--lines", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--params", default=str(HERE / "params.json"))
    ap.add_argument("--max-stale-days", type=int, default=STALE_PLAYER_DAYS)
    a = ap.parse_args(argv)
    params = json.loads(Path(a.params).read_text())
    rows, _ = C.load(a.data, a.freeze_utc)
    e = engine_before(rows, a.cutoff_utc, params)
    with open(a.lines, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        lines, cols = list(rd), list(rd.fieldnames or [])
    out = price_rows(e, lines, params, cutoff_utc=a.cutoff_utc, max_stale_days=a.max_stale_days)
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols + [c for c in OUT_EXTRA if c not in cols])
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()
