"""Price captured DraftKings rows against an immutable Hero 2026 prediction file.

Input CSV columns (one price per row): player, market in {outright, top5, top10, matchup},
odds_american, opponent (matchup only), tie_offered (Y/N, matchup only), captured_utc, source.
Model probabilities come ONLY from the prediction file; odds are never turned into probabilities
except the break-even 1/decimal shown for comparison. Output is PAPER / 0u / NON_COUNTED.

Settlement (DraftKings house rules v11 06/18/2026, golf section, sha256 d28eb0b0...):
  outright: playoff decides -> no dead heat; Top-N: dead-heat reduction -> EV = E[share]*dec - 1;
  matchup: if "Tie" offered, tie loses the player bet; otherwise the golf section applies DHR
  (half odds) while the general 2-selection rule says push -> CONFLICT, priced both ways and
  REJECTED unless the capture records which rule the market used.
"""
import csv, json, sys

WOODS = "Tiger Woods"


def dec(a):
    a = int(a)
    if a == 0 or -100 < a < 100:
        raise ValueError("INVALID_ODDS")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def price(pred, rows, extreme_ev=0.25):
    card = {r["name"]: r for r in pred["card"]}
    mu = {(v["i"], v["j"]): v for v in pred["matchups_72h"].values()}
    out = []
    for row in rows:
        rec = dict(row)
        reasons = []
        try:
            d = dec(row["odds_american"])
        except (ValueError, TypeError, KeyError):
            rec.update(status="REJECTED", reasons=["INVALID_ODDS"])
            out.append(rec)
            continue
        rec["break_even"] = round(1 / d, 5)
        mkt, name = row.get("market"), row.get("player")
        if name == WOODS or row.get("opponent") == WOODS:
            reasons.append("WOODS_NO_SKILL_DATA_ASSUMPTION_ONLY")
        if mkt in ("outright", "top5", "top10"):
            key = "win" if mkt == "outright" else mkt
            if name not in card:
                rec.update(status="REJECTED", reasons=["PLAYER_NOT_IN_MODEL"])
                out.append(rec)
                continue
            m = card[name][key]
            p, lo = m["p"], m["sens_min"]
            rec.update(model_p=p, fair_american=m["fair_american"], mc_se=m["mc_se"],
                       ev=round(p * d - 1, 4), ev_at_sens_min=round(lo * d - 1, 4))
            if rec["ev"] > 0 and rec["ev_at_sens_min"] <= 0:
                reasons.append("EDGE_NOT_ROBUST_TO_SENSITIVITY")
        elif mkt == "matchup":
            a, b = name, row.get("opponent")
            v = None
            if (a, b) in mu:
                x = mu[(a, b)]
                v = (x["i_win"], x["tie"], x["j_win"])
            elif (b, a) in mu:
                x = mu[(b, a)]
                v = (x["j_win"], x["tie"], x["i_win"])
            if v is None:
                rec.update(status="REJECTED", reasons=["PAIR_NOT_IN_MODEL"])
                out.append(rec)
                continue
            pw, pt, pl = v
            tie = str(row.get("tie_offered", "")).upper()
            ev_push = pw * d + pt - 1
            ev_dhr = pw * d + pt * d / 2 - 1
            rec.update(model_p_win=round(pw, 5), model_p_tie=round(pt, 5),
                       ev_if_tie_loses=round(pw * d - 1, 4), ev_if_push=round(ev_push, 4),
                       ev_if_dead_heat=round(ev_dhr, 4))
            if tie == "Y":
                rec["ev"] = rec["ev_if_tie_loses"]
            else:
                reasons.append("MATCHUP_TIE_SETTLEMENT_UNVERIFIED")
                rec["ev"] = round(min(ev_push, ev_dhr), 4)
        else:
            rec.update(status="REJECTED", reasons=["UNSUPPORTED_MARKET"])
            out.append(rec)
            continue
        if rec.get("ev", -1) > extreme_ev:
            reasons.append("EXTREME_EDGE_INVESTIGATE")
        if rec.get("ev", -1) <= 0:
            reasons.append("NO_POSITIVE_EV")
        rec["status"] = "REJECTED" if reasons else "RESEARCH_CANDIDATE_PAPER_0U"
        rec["reasons"] = reasons
        out.append(rec)
    return out


if __name__ == "__main__":
    pred = json.load(open(sys.argv[1]))
    rows = list(csv.DictReader(open(sys.argv[2])))
    print(json.dumps(price(pred, rows), indent=1))
