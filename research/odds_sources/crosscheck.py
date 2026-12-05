"""Cross-check normalized sources against ESPN core odds (reference, NOT ground truth).

Game matching: same sport, same ESPN home/away team ids, and either |commence
diff| <= 18h or (no commence) game_date within +/-1 day.  If a source lists the
teams the other way round (neutral sites), the pair is matched with sides
swapped and lines negated; such matches are counted separately.
Line agreement is measured on the HOME spread line / total line; price
agreement only where the line is identical.
"""
from __future__ import annotations
import pandas as pd
import numpy as np


def _key_side(df, market):
    side = "home" if market in ("spread", "moneyline") else "over"
    return df[(df.market == market) & (df.side == side)]


def _prep(df):
    df = df[df.home_team_id.notna() & df.away_team_id.notna()].copy()
    df["ct"] = pd.to_datetime(df.commence_utc, utc=True, errors="coerce", format="mixed")
    df["gd"] = pd.to_datetime(df.game_date, errors="coerce")
    return df


def match(ref, cand, market, period="fg"):
    """Return merged frame of (ref, cand) rows for one market/period."""
    r = _prep(_key_side(ref[ref.period == period], market))
    c = _prep(_key_side(cand[cand.period == period], market))
    if r.empty or c.empty:
        return pd.DataFrame()
    r = r.drop_duplicates(["source_event_id"])
    c = c.sort_values("timestamp_utc").drop_duplicates(["source_event_id"], keep="last")
    out = []
    for swapped in (False, True):
        cc = c.copy()
        if swapped:
            cc["home_team_id"], cc["away_team_id"] = c["away_team_id"].values, c["home_team_id"].values
            if market == "spread":
                cc["line"] = -cc["line"]
                # swapped spread/ML price belongs to the other side; drop it (line check only)
                cc["price_american"] = np.nan
            if market == "moneyline":
                cc["price_american"] = np.nan
        m = r.merge(cc, on=["home_team_id", "away_team_id"], suffixes=("_ref", "_cand"))
        if m.empty:
            continue
        dt = (m.ct_ref - m.ct_cand).abs()
        dd = (m.gd_ref - m.gd_cand).abs()
        ok = np.where(m.ct_ref.notna() & m.ct_cand.notna(), dt <= pd.Timedelta(hours=18), dd <= pd.Timedelta(days=1))
        m = m[ok].copy()
        m["swapped"] = swapped
        out.append(m)
    if not out:
        return pd.DataFrame()
    m = pd.concat(out).drop_duplicates(["source_event_id_ref"], keep="first")
    return m


def agreement(m, market):
    if m.empty:
        return {"matched_games": 0}
    res = {"matched_games": int(len(m)), "swapped_orientation": int(m.swapped.sum())}
    if market != "moneyline":
        d = (m.line_ref - m.line_cand).abs()
        d = d[d.notna()]
        res.update(lines_compared=int(len(d)), line_exact=round(float((d == 0).mean()), 4) if len(d) else None,
                   line_within_0_5=round(float((d <= 0.5).mean()), 4) if len(d) else None,
                   line_within_1_5=round(float((d <= 1.5).mean()), 4) if len(d) else None,
                   line_mad=round(float(d.mean()), 3) if len(d) else None,
                   line_max_abs_diff=float(d.max()) if len(d) else None)
        same = m[(m.line_ref == m.line_cand) & m.price_american_ref.notna() & m.price_american_cand.notna()]
    else:
        same = m[m.price_american_ref.notna() & m.price_american_cand.notna()]
    if len(same):
        pdiff = (same.price_american_ref - same.price_american_cand).abs()
        ip = lambda a: np.where(a > 0, 100 / (np.abs(a) + 100), np.abs(a) / (np.abs(a) + 100))
        idiff = np.abs(ip(same.price_american_ref.values) - ip(same.price_american_cand.values))
        res.update(prices_compared=int(len(same)), price_exact=round(float((pdiff == 0).mean()), 4),
                   implied_prob_within_1pt=round(float((idiff <= 0.01).mean()), 4),
                   implied_prob_mad=round(float(idiff.mean()), 4))
    return res
