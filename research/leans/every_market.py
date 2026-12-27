"""Every-market card: for each game and each DK market, the side the model likes more than DK does.

PAPER / 0u / UNVALIDATED. Input rows (any sport): sport, game, market, pick, odds (American), p_model,
p_market (DK no-vig), reason; optional held (runner guard status) and evidence ("NEGATIVE" = this kind
of lean lost in a chronological backtest). Output lists, per game and market, the side with the
largest model-minus-DK chance, its EV at the DK price, and a flag: HELD, C, or blank.
INVENTORY keeps every sport/market family visible; a family we cannot price says why
(NO_DATA / NO_PRICE / NO_MODEL / OUT_OF_SCOPE) instead of disappearing.

Fail-closed rules: row sport must equal its key (SPORT_MISMATCH); the same game/market/pick twice is refused
(DUPLICATE_OFFER); game names are compared NFC-normalised and stripped; any market with the word alt/alternate
is NO BET (owner: no alts); a market whose INVENTORY status is not PRICED is NO BET with that status; an
unparseable price ("pk") makes only that row NO BET ("EVEN" = +100, unicode minus accepted).
held / postseason: "", "false", "0", "no", "none", "ok" (any case) mean not set; any other text is set.
NOT checked here: the runner's model-vs-DK gap hold (RISK_POLICY 12-pt gap) and other runner guards.
Callers MUST pass the runner's held flag (held = hold reason) on every row it withheld."""
import json
import math
import re
import sys
import unicodedata

PRICED = "PRICED"
# Player props are shown as leans, never bets, until a prop model passes a pregame two-sided DK test.
LEAN_PROPS = "LEAN_ONLY: unvalidated prop model (no prop model has beaten DK)"
PROP_PREFIX = "Prop "   # prop rows use market "Prop <Market>: <player>" -> family "Player props"
# cfb_run_it.bowl_over_bias: every Over lean in a postseason CFB game is held (#431 totals bias, +5.5 pts on 2026 wk 4-12)
BIAS_431 = "BIAS_SUSPECT_431 (bowl Over)"
# Owner 2026-12-26 ("All"): R2 margins run ~0.65x the closing spread and the card rule lost on the
# 2021-25 holdout (ML dogs -12% n=284, spread dogs -2% n=545, favourites -22..-26%); the model adds no
# information beyond the close. Side markets are held; would-be bets are listed as leans that lost on test.
NO_INFO = "NO_INFO_OVER_DK (2021-25 test: model adds nothing beyond the close)"
NO_INFO_MARKETS = {"NFL": {"Spread", "Moneyline", "1H Spread", "1H ML"}, "CFB": {"Spread", "ML", "1H Spread", "1H ML"}}
# Totals audit 2026-12-26: NFL model total = 0.66x the close (2021-25), no information beyond it (2026
# significantly wrong-way), card rule -4.8% (Overs -10%); CFB totals run +4.35 high. Same hold as sides,
# for every total and team-total market name (e.g. "Total", "1H Total", "A TT", "1H Team Total").
NO_INFO_TOTALS = {"NFL", "CFB"}


def no_info(sport, market):
    """Every NFL/CFB game market is held, whatever its spelling (Dot review of bc7cc968: "ML", "SPREAD",
    "total", "TEAM_TOTAL", "1H Moneyline" bypassed a name list). Props and alts are routed before this."""
    return sport in NO_INFO_TOTALS or market in NO_INFO_MARKETS.get(sport, ())
PRICE_MIN, PRICE_MAX = -179, 199   # owner ruling 2026-12-26 (LEAN-2): no long odds
BLEND_MODEL = 0.30   # NFL runit_ledger.BLEND_MODEL and CFB P_BLEND_MODEL (owner "Keep 30", 2026-12-26)
EV_MAX = 0.25        # NFL runner: model-only EV above 25% is held as an outlier (held_outlier_ev_gt_25pct)
EV_FLOOR = 0.02   # the NFL/CFB runners' existing minimum EV ("below_2pct"); not a new threshold
INVENTORY = {
    "NFL": {"Spread": PRICED, "Total": PRICED, "Moneyline": PRICED, "1H Spread": PRICED, "1H Total": PRICED,
            "1H ML": PRICED, "Team Total": PRICED, "1H Team Total": PRICED,
            "Alt lines": "OUT_OF_SCOPE: owner ruling, no alts",
            "Player props": LEAN_PROPS,
            "2H / quarters": "NO_MODEL"},
    "CFB": {"Spread": PRICED, "Total": PRICED, "ML": PRICED, "1H Spread": PRICED, "1H Total": PRICED,
            "Team Total": PRICED, "Alt lines": "OUT_OF_SCOPE: owner ruling, no alts",
            "Player props": "OUT_OF_SCOPE: owner pricing scope (no CFB props)", "2H / quarters": "NO_MODEL"},
    "CBB": {"Spread": PRICED, "Total": PRICED, "Moneyline": PRICED, "1H Spread": PRICED, "1H Total": PRICED,
            "1H ML": PRICED, "Team Total": PRICED, "Alt lines": "OUT_OF_SCOPE: owner ruling, no alts",
            "Player props": LEAN_PROPS, "2H": "NO_MODEL"},
    "MLB": {"Run line / total / ML / F5 / props": "NO_DATA: off-season, maintenance only"},
    "PGA": {"Outrights / matchups / props": "NO_DATA: on hold"},
}


ALT_RE = re.compile(r"(?<![a-z])alt(?:ernate|\.)?(?=[^a-z]|$|spread|total|line|tt|ml)", re.I)   # "AltSpread", "Alt_Spread"; not "Baltimore TT"
OVER_RE = re.compile(r"(?<![a-z])(?:over(?![a-z])|o(?=\s*\d))", re.I)   # "Over 40.5", "O 40.5", "o40.5"; not "Overton"
_UNSET = ("", "false", "0", "no", "none", "ok")
ALT_STATUS = "OUT_OF_SCOPE: owner ruling, no alts"


def _set(v):
    """held / postseason: a false-like string is not set; any other non-empty text is (fail toward holding)."""
    return v.strip().casefold() not in _UNSET if isinstance(v, str) else bool(v)


def _key(s):
    """NFKC, zero-width removed, whitespace collapsed (break test EM-5: "A  @ B" was a second offer)."""
    s = re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", unicodedata.normalize("NFKC", str(s)))
    return re.sub(r"\s+", " ", s).strip()


def _cell(s):
    """Rendered text: no '|' or line breaks (they would break or forge table / owner-view lines)."""
    return " ".join(str(s).replace("|", "/").split())


def _is_over(r):
    d = r.get("direction")
    if d is not None and str(d).strip():
        return str(d).strip().casefold() in ("over", "o", "ov")
    return bool(OVER_RE.search(str(r["pick"])))


def label(market, pick):
    """Pick text that names its market (\"Marshall TT Over 24.5\", \"1H Over 20.5\", \"X ML\", \"1H X ML\")."""
    if ("TT" in market or "Team Total" in market) and "TT" not in pick and "Team Total" not in pick:
        return f"{market} {pick}"
    out = pick
    if (market in ("ML", "Moneyline") or market.endswith((" ML", " Moneyline"))) and not re.search(r"\bML\b", pick):
        out = f"{out} ML"
    if market.startswith("1H") and "1H" not in pick:
        out = f"1H {out}"
    return out


def _odds(a):
    """American odds as float; "EVEN" = +100, unicode minus accepted; None when the text is not a price."""
    if isinstance(a, str):
        t = a.strip().replace("\u2212", "-")
        if t.upper() in ("EVEN", "EV"):
            return 100.0
        try:
            return float(t)
        except ValueError:
            return None
    return float(a)


def _dec(a):
    a = _odds(a)
    if a is None or -100 < a < 100:
        raise ValueError("BAD_AMERICAN_ODDS")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def _show(a):
    a = _odds(a)
    return f"{round(a):+d}" if a is not None and math.isfinite(a) else "n/a"


PROP_STAT_RE = re.compile(r"\b(receptions?|receiving|rushing|rush|passing|pass|completions?|attempts|interceptions?|"
                          r"touchdowns?|anytime|scorer|longest|rebounds|assists|threes|3pm|steals|blocks|"
                          r"turnovers|pra|strikeouts|player props?|points|pts|yds|yards|sacks|tackles|tds?|first td)\b", re.I)


def family_status(sport, market):
    """A prop row ("Prop <Market>: <player>", or any market naming a player stat) maps to its sport's
    "Player props" family, so a bare "Receptions" row can no longer default to PRICED and BET.
    Other unlisted markets keep the existing default (PRICED)."""
    market = _key(market)
    if market.casefold().startswith(PROP_PREFIX.casefold()) or PROP_STAT_RE.search(market) or ":" in market:
        return INVENTORY[sport].get("Player props", "NO_MODEL: player props")
    fam = canonical_family(sport, market)
    if fam is None:
        return UNRECOGNISED   # fail closed (break test 2026-12-27 EM-1..3): unknown names never default to PRICED
    return INVENTORY[sport].get(fam, PRICED)


UNRECOGNISED = "NO_MODEL: unrecognised market name"
TT_RE = re.compile(r"(?<![a-z])tt(?![a-z])|team[ _]?total", re.I)
HALF_RE = re.compile(r"(?<![a-z0-9])(1h|1st[ _]?half|first[ _]?half|h1)(?![a-z])", re.I)


def canonical_family(sport, market):
    """Map a market name to its INVENTORY family, or None. Team totals ("Marshall TT", "IND 1H 1H TT",
    "1H Team Total") map by shape; everything else must match a family name after casefold and the
    aliases ML/Moneyline/Money Line, Totals, Point Spread, First Half/1st Half -> 1H."""
    m = _key(market).replace("_", " ")
    half = bool(HALF_RE.search(m))
    if TT_RE.search(m):
        return "1H Team Total" if half else "Team Total"
    m = HALF_RE.sub("1H", m).casefold()
    m = re.sub(r"money ?line", "ml", m)
    m = re.sub(r"\btotals\b", "total", m)
    m = re.sub(r"\bpoint spread\b", "spread", m)
    m = re.sub(r"\s+", " ", m).strip()
    for fam in INVENTORY[sport]:
        f = re.sub(r"money ?line", "ml", fam.casefold())
        if f == m:
            return fam
    return None


def build(rows_by_sport):
    games, seen = {}, {s: set() for s in INVENTORY}
    for sport, rows in rows_by_sport.items():
        if sport not in INVENTORY:
            raise ValueError(f"UNKNOWN_SPORT {sport}")
        best, offers = {}, set()
        for r in rows:
            if r.get("sport") != sport:
                raise ValueError(f"SPORT_MISMATCH row sport {r.get('sport')!r} under key {sport}")
            game, market = _key(r["game"]), _key(r["market"])
            if (game, market, _key(r["pick"])) in offers:
                raise ValueError(f"DUPLICATE_OFFER {game} {market} {r['pick']}")
            offers.add((game, market, _key(r["pick"])))
            pm, pk = float(r["p_model"]), float(r["p_market"])
            if not (0 <= pm <= 1 and 0 <= pk <= 1):
                raise ValueError("PROBABILITY_OUT_OF_RANGE")
            pp = float(r.get("p_push") or 0)
            if not 0 <= pp < 1 or pm + pp > 1 + 1e-9:
                raise ValueError("PUSH_PROBABILITY_OUT_OF_RANGE")
            k = (game, market)
            gap = pm / (1 - pp) - pk   # both as chance of winning given no push
            if k not in best or gap > best[k][0] or (gap == best[k][0] and str(r["pick"]) < str(best[k][1]["pick"])):
                best[k] = (gap, r)
            if not ALT_RE.search(market) and family_status(sport, market) == PRICED:   # alt/prop never listed as PRICED
                seen[sport].add(market)
        g = games.setdefault(sport, {})
        for (game, market), (gap, r) in best.items():
            held = (r.get("held") if _set(r.get("held")) else None) or (
                BIAS_431 if sport == "CFB" and _set(r.get("postseason")) and _is_over(r) else None)
            flag = "HELD" if held else ("C" if str(r.get("evidence") or "").strip().upper() == "NEGATIVE" else "")
            pp = float(r.get("p_push") or 0)   # a push refunds the stake (runner _row convention)
            odds = _odds(r["odds"])
            d = _dec(odds) if odds is not None else float("nan")
            ev = float(r["p_model"]) * d + pp - 1
            bw = BLEND_MODEL * float(r["p_model"]) + (1 - BLEND_MODEL) * float(r["p_market"]) * (1 - pp)
            ev_blend = bw * d + pp - 1
            status = ALT_STATUS if ALT_RE.search(market) else family_status(sport, market)
            if (status == LEAN_PROPS and odds is not None and PRICE_MIN <= odds <= PRICE_MAX and not flag
                    and EV_FLOOR <= ev <= EV_MAX and ev_blend > 0):
                call = "LEAN (prop, not a bet)"
            elif status != PRICED:
                call = "NO BET: " + status
            elif odds is None:
                call = "NO BET: bad price"
            elif not PRICE_MIN <= odds <= PRICE_MAX:
                call = "NO BET: outside owner price range"
            elif flag:
                call = "NO BET: " + ((BIAS_431 if held == BIAS_431 else "held by guard") if flag == "HELD" else "lost in backtest")
            else:
                call = ("NO BET: model too far from DK (outlier)" if ev > EV_MAX else
                        "BET (paper 0.25u)" if ev >= EV_FLOOR and ev_blend > 0 else "NO BET: too close to DK")
            lost_lean = call.startswith("BET") and no_info(sport, market)
            if lost_lean:
                call = "NO BET: " + NO_INFO
            g.setdefault(game, []).append(dict(market=market, pick=r["pick"], label=label(market, r["pick"]), odds=r["odds"],
                                               p_model=float(r["p_model"]), p_market=float(r["p_market"]),
                                               gap_pts=gap * 100, ev=ev, ev_blend=ev_blend, flag=flag, call=call, lost_lean=lost_lean, reason=str(r.get("reason", "")).split(";")[0]))
        for lines in g.values():
            lines.sort(key=lambda x: (-x["gap_pts"], str(x["pick"])))
    inv = {s: dict(m) for s, m in INVENTORY.items()}
    for s, ms in seen.items():
        for m in ms:
            fam = next((f for f in inv[s] if f == m or (f == "Team Total" and "TT" in m and "1H" not in m)
                        or (f == "1H Team Total" and "1H" in m and "TT" in m)), None)
            if fam is None:
                inv[s][m] = PRICED
    return {"schema": "sportsedge-every-market-v1", "status": "PAPER / 0u / UNVALIDATED", "games": games,
            "inventory": inv}


def grade(ev_blend):
    """Owner view: one 0-99 grade and an icon from the runners' 30/70 blended EV at the DK price.
    1% = 60, 2% = 70, 4% = 90, capped at 99. The grade is the size of the edge, not proof it wins."""
    g = min(99, round(50 + ev_blend * 1000))
    return g, ("🔥" if g >= 90 else "🟢" if g >= 70 else "🟡")


EVERY_GAME_SKIP = ("NO BET: OUT_OF_SCOPE", "NO BET: NO_MODEL", "NO BET: outside owner price range",
                   "NO BET: held by guard", "NO BET: " + BIAS_431, "NO BET: model too far from DK", "LEAN")


def every_game(card):
    """Owner 2026-12-27 ("produce bets for every game"): one pick per game, the line with the highest 30/70
    blended EV among game markets inside the owner's price range. Alts, props, unmodelled or
    unrecognised markets, runner-guard holds (incl. the EV > EV_MAX outlier hold) and the bowl-Over hold never qualify. Each pick keeps its own
    call, so a pick that is not a BET is a lean. Sorted by blended EV within sport."""
    out = []
    for sport, games in card["games"].items():
        rows = []
        for g, lines in games.items():
            ok = [x for x in lines if not x["call"].startswith(EVERY_GAME_SKIP) and x.get("odds") is not None
                  and not ALT_RE.search(_key(x["market"])) and canonical_family(sport, x["market"]) is not None
                  and family_status(sport, x["market"]) == PRICED
                  and math.isfinite(float(x["ev_blend"]))]
            if ok:
                rows.append((sport, g, max(ok, key=lambda x: (x["ev_blend"], str(x["pick"])))))
        out += sorted(rows, key=lambda t: -t[2]["ev_blend"])
    return out


def simple(card):
    """Owner view: only BET lines, each as icon, grade, pick, DK price. Details stay in markdown()."""
    out = ["SportsEdge bets (paper 0.25u, not proven): 🔥 90+  🟢 70-89  🟡 under 70", ""]
    for sport, games in card["games"].items():
        bets = [(g, x) for g, lines in games.items() for x in lines if x["call"].startswith("BET")]
        if not bets:
            continue
        out.append(f"{sport}")
        for g, x in sorted(bets, key=lambda b: -b[1]["ev_blend"]):
            gr, icon = grade(x["ev_blend"])
            out.append(f"{icon} {gr}  {_cell(x['label'])}  ({_show(x['odds'])})  {_cell(g)}")
        out.append("")
    lost = [(s, g, x) for s, games in card["games"].items() for g, lines in games.items() for x in lines
            if x.get("lost_lean")]
    if lost:
        out.append("Held leans, not bets (NFL lost on the 2021-25 test; CFB same pattern, untested):")
        for s, g, x in sorted(lost, key=lambda b: -b[2]["ev_blend"]):
            gr, icon = grade(x["ev_blend"])
            out.append(f"{icon} {gr}  {_cell(x['label'])}  ({_show(x['odds'])})  {_cell(g)}")
        out.append("")
    leans = [(s, g, x) for s, games in card["games"].items() for g, lines in games.items() for x in lines
             if x["call"].startswith("LEAN")]
    if leans:
        out.append("Prop leans (not bets, model unproven):")
        for s, g, x in sorted(leans, key=lambda b: -b[2]["ev_blend"]):
            gr, icon = grade(x["ev_blend"])
            out.append(f"{icon} {gr}  {_cell(x['pick'])}  ({_show(x['odds'])})  {_cell(g)}")
        out.append("")
    picks = every_game(card)
    if picks:
        out.append("Every game, one pick (owner 2026-12-27; leans unless listed above as a bet, unproven):")
        for s, g, x in picks:
            gr, icon = grade(x["ev_blend"])
            out.append(f"{icon} {max(gr, 1)}  {_cell(x['label'])}  ({_show(x['odds'])})  {_cell(g)}  [{s}]")
        out.append("")
    no = [s for s, f in card["inventory"].items() if not any(
        x["call"].startswith("BET") for lines in card["games"].get(s, {}).values() for x in lines)]
    if no:
        out.append("No bets: " + ", ".join(no))
    return "\n".join(out)


def markdown(card):
    out = ["# SportsEdge every-market card (PAPER / 0u / UNVALIDATED)", "",
           "Per market: the side the model likes more than DK. HELD = runner guard blocked it (model-vs-DK gap "
           "too large to trust); C = this kind of lean lost in a chronological backtest.", ""]
    for sport, fams in card["inventory"].items():
        out += [f"## {sport}", ""]
        if not card["games"].get(sport):
            out += ["No games priced on this card.", ""]
        for game, lines in card["games"].get(sport, {}).items():
            out += [f"### {_cell(game)}", "", "| Market | Model likes | DK | Model % | DK % | Gap | EV | Call | Model number |",
                    "|---|---|---|---|---|---|---|---|---|"]
            out += [f"| {_cell(x['market'])} | {_cell(x['pick'])} | {_show(x['odds'])} | {x['p_model']:.0%} | {x['p_market']:.0%} | "
                    f"{x['gap_pts']:+.0f} | {x['ev']:+.1%} | {x['call']} | {_cell(x['reason'])} |" for x in lines]
            out.append("")
        unpriced = [f"{f}: {s}" for f, s in fams.items() if s != PRICED]
        if unpriced:
            out += ["Not priced:"] + [f"- {u}" for u in unpriced] + [""]
    return "\n".join(out)


if __name__ == "__main__":   # every_market.py spec.json out.json ; spec = {sport: rows_path}
    # Rows MUST carry the runner's held flag (hold reason) for every row the runner withheld: this card does
    # not re-run the runner's gap/outlier guards, so a missing held flag can list a runner-held row as a BET.
    spec = json.load(open(sys.argv[1]))
    card = build({s: json.load(open(p)) for s, p in spec.items()})
    json.dump(card, open(sys.argv[2], "w"), indent=1)
    open(sys.argv[2].rsplit(".", 1)[0] + ".md", "w").write(markdown(card))
    print(simple(card))
