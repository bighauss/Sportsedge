"""Run every ESPN cross-check that has overlapping games and write
$ODDS_DATA_ROOT/normalized/crosscheck_all.csv (+ printed table).
ESPN is a REFERENCE, not ground truth.  Candidate rows are restricted to one
book and one timestamp_kind before matching; for snapshot sources the last
pre-commence snapshot per game is used."""
from __future__ import annotations
import sys
import pandas as pd
from .adapters._base import DATA_ROOT
from .crosscheck import match, agreement

N = DATA_ROOT / "normalized"
COLS = ["source", "sport", "season", "game_date", "commence_utc", "home_team_id", "away_team_id", "sportsbook", "is_consensus",
        "market", "period", "side", "line", "price_american", "timestamp_utc", "timestamp_kind", "close_trust", "source_event_id"]
_cache = {}


def P(name):
    if name not in _cache:
        p = N / f"{name}.parquet"
        _cache[name] = pd.read_parquet(p, columns=COLS) if p.exists() else pd.DataFrame(columns=COLS)
    return _cache[name]


def espn(sport):
    return pd.concat([P(f"espn_core_odds_{sport.lower()}")])


def sel(df, sport=None, book=None, kind=None, trust=None, seasons=None):
    m = pd.Series(True, index=df.index)
    if sport: m &= df.sport == sport
    if book: m &= df.sportsbook == book
    if kind: m &= df.timestamp_kind == kind
    if trust: m &= df.close_trust == trust
    if seasons: m &= df.season.isin(seasons)
    return df[m]


# (label, sport, ref_book, ref_kind, cand_source, cand_book, cand_kind, cand_trust, markets, period)
CHECKS = []
for sp in ("NBA", "NHL", "NFL", "MLB", "CFB"):
    for b in ("draftkings", "fanduel", "betmgm", "williamhill_us", "espnbet"):
        CHECKS.append((f"{sp} ESPN-DK close vs TheOddsGap {b} last pre-commence snapshot", sp, "draftkings", "close",
                       "theoddsgap_sample_week", b, "snapshot", "snapshot_pre_commence", ("spread", "total", "moneyline"), "fg"))
for sp in ("NBA", "NHL"):
    for b in ("draftkings", "fanduel", "bet365"):
        CHECKS.append((f"{sp} ESPN-DK close vs odds-api.io {b} close", sp, "draftkings", "close", "oddsapiio_closing_sample", b,
                       "close", None, ("spread", "total", "moneyline"), "fg"))
for sp in ("NFL", "MLB"):
    for rb in ("draftkings", "espn_bet"):
        ab = "espn_bet" if rb == "espn_bet" else "draftkings"
        for rk in ("close", "open"):
            CHECKS.append((f"{sp} ESPN-{rb} {rk} vs archangel {ab} {rk}", sp, rb, rk, "archangel0x01_kaggle", ab, rk, None,
                           ("spread", "total", "moneyline"), "fg"))
CHECKS += [
    ("NFL ESPN-DK close vs nflverse (unattributed close)", "NFL", "draftkings", "close", "nflverse_nfldata_games", "unattributed:nflverse", "close", None, ("spread", "total", "moneyline"), "fg"),
    ("NFL ESPN-DK close vs spreadspoke (unattributed)", "NFL", "draftkings", "close", "spreadspoke_nfl", None, "close", None, ("spread", "total"), "fg"),
    ("NFL ESPN-DK close vs BetMGM via Yahoo", "NFL", "draftkings", "close", "mgm_via_yahoo", "betmgm", None, None, ("spread", "total", "moneyline"), "fg"),
    ("NBA ESPN-DK close vs BetMGM via Yahoo", "NBA", "draftkings", "close", "mgm_via_yahoo", "betmgm", None, None, ("spread", "total", "moneyline"), "fg"),
    ("NBA ESPN-DK close vs cviax (era-labelled)", "NBA", "draftkings", "close", "cviaxmiwnptr_nba", None, "close", None, ("spread", "total", "moneyline"), "fg"),
    ("NFL ESPN-DK close vs SBRO (unattributed close)", "NFL", "draftkings", "close", "sbro_via_finned_tech", "unattributed:sbro", "close", None, ("spread", "total", "moneyline"), "fg"),
]
for src_, bk, lab in (("nflverse_nfldata_games", "unattributed:nflverse", "nflverse"), ("spreadspoke_nfl", None, "spreadspoke"),
                      ("mgm_via_yahoo", "betmgm", "BetMGM via Yahoo"), ("minmaxxxer_consensus", None, "minmaxxxer consensus")):
    CHECKS.append((f"NFL ESPN-ESPNBET close vs {lab}", "NFL", "espn_bet", "close", src_, bk, None if src_ == "mgm_via_yahoo" else "close", None,
                   ("spread", "total", "moneyline"), "fg"))
CHECKS.append(("MLB ESPN-ESPNBET close vs minmaxxxer consensus close", "MLB", "espn_bet", "close", "minmaxxxer_consensus", None, "close", None, ("spread", "total"), "fg"))
for sp in ("NFL", "NBA", "NHL", "MLB"):
    CHECKS.append((f"{sp} ESPN-DK close vs minmaxxxer consensus close", sp, "draftkings", "close", "minmaxxxer_consensus", None, "close", None, ("spread", "total"), "fg"))
for rb, cb in (("draftkings", "draftkings"), ("espn_bet", "espn_bet")):
    for rk, ck in (("close", "last_listed"), ("open", "open"), ("open", "last_listed")):
        CHECKS.append((f"CFB ESPN-{rb} {rk} vs cfbfastR {cb} {ck}", "CFB", rb, rk, "cfbfastr_cfb_line_odds", cb, ck, None,
                       ("spread", "total", "moneyline"), "fg"))
# CBB (ESPN cache, holdout excluded at load)
for b in ("draftkings", "fanduel", "betmgm", "bovada"):
    for rk in ("close", "open"):
        CHECKS.append((f"CBB ESPN-DK {rk} vs JDSB123 {b} snapshot", "CBB", "draftkings", rk, "jdsb123_ncaam_oddsapi", b, "snapshot", None, ("spread", "total", "moneyline"), "fg"))
    CHECKS.append((f"CBB ESPN-ESPNBET close vs JDSB123 {b} snapshot", "CBB", "espn_bet", "close", "jdsb123_ncaam_oddsapi", b, "snapshot", None, ("spread", "total", "moneyline"), "fg"))


def run():
    out = []
    for label, sp, rb, rk, src, cb, ck, ct, markets, per in CHECKS:
        ref = sel(espn(sp), sport=sp, book=rb, kind=rk)
        cand = sel(P(src), sport=sp, book=cb, kind=ck, trust=ct)
        if cb is None:
            # one row per game: pick the first sportsbook key present per game (era-labelled sources)
            cand = cand.copy()
        for mk in markets:
            m = match(ref, cand, mk, per) if len(ref) and len(cand) else pd.DataFrame()
            a = agreement(m, mk)
            if a.get("matched_games", 0) == 0:
                continue
            rec = dict(check=label, sport=sp, ref_book=rb, ref_kind=rk, cand_source=src, cand_book=cb or "(source)", cand_kind=ck,
                       market=mk, period=per, **a)
            if len(m):
                rec["ref_dates"] = f"{m.game_date_ref.min()}..{m.game_date_ref.max()}"
                if "timestamp_utc_cand" in m and m.timestamp_utc_cand.notna().any():
                    lead = (pd.to_datetime(m.commence_utc_cand, utc=True, format="mixed") -
                            pd.to_datetime(m.timestamp_utc_cand, utc=True, format="mixed")).dt.total_seconds() / 60
                    rec["cand_lead_min_median"] = round(float(lead.median()), 1)
                    if mk != "moneyline" and lead.notna().any():
                        d = (m.line_ref - m.line_cand).abs()
                        near = lead <= 15
                        if near.any():
                            rec["line_exact_if_lead_le_15min"] = round(float((d[near] == 0).mean()), 4)
                            rec["n_lead_le_15min"] = int(near.sum())
                        if (~near).any():
                            rec["line_exact_if_lead_gt_15min"] = round(float((d[~near] == 0).mean()), 4)
                            rec["n_lead_gt_15min"] = int((~near).sum())
            out.append(rec)
            print(f"{label:70s} {mk:9s} n={a['matched_games']:5d} exact={a.get('line_exact')} mad={a.get('line_mad')} "
                  f"price_exact={a.get('price_exact')} ip1={a.get('implied_prob_within_1pt')}", flush=True)
    df = pd.DataFrame(out)
    df.to_csv(N / "crosscheck_all.csv", index=False)
    return df


if __name__ == "__main__":
    run()
