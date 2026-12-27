"""Owner DK screenshot rows -> cbb_run_it board CSV, with prices bound by team identity. PAPER / 0u.

This is the converter used for the Dec 19 2026 owner-screenshot run. Its input is the JSON that
the screenshot parser produces from DK's rendered pages. It pulls no prices from any API.

Each game is matched to the CBBD schedule in both orientations, because DK and CBBD can list the
two teams the other way round. Every price is bound to the team it belongs to, never to a
position on the page. A swapped orientation is accepted only at a neutral site. At a home venue
it is withheld, because it means the two sources disagree about who is at home.

Every refusal is returned with a reason: no unique match, tip time over 15 min apart, an owner
exclusion, a home/away conflict, no team total game, or an ambiguous team-total side. A
conflicting duplicate quote stops the build. Owner exclusions reuse
models/common/owner_price_scope.excluded. The ML band is left to cbb_run_it, which already
refuses those rows with a reason.

Input rows:
  lines  {time_ct:'11:00 AM', away, home, sp:[away_line, away_px, home_line, home_px],
          tot:['O 159.5', over_px, 'U 159.5', under_px], ml:[away_px, home_px] or []}
  tt     {team, over:'83.5', op, up}
  lookup {away_cbbd, home_cbbd, tip_utc:'...Z', neutral:'True'|'False'}
"""
import csv
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

try:
    from models.common.owner_price_scope import excluded
except ImportError:  # run as a script from models/cbb
    sys.path.insert(0, __file__.rsplit("/models/", 1)[0])
    from models.common.owner_price_scope import excluded

COLS = "sport,home,away,period,market,line,price_a,price_b,tip_utc,source".split(",")
TIP_TOLERANCE_S = 900
ALIAS = {"umass": "massachusetts", "appalachianstate": "appstate", "appalachiannstate": "appstate", "mdeasternshore": "marylandeasternshore",
         "mdeastern": "marylandeasternshore", "saintjosephs": "stjosephs", "albanyny": "ualbany", "etsu": "easttennesseestate", "umkc": "kansascity",
         "semissouri": "southeastmissouristate", "csubakersfield": "calstatebakersfield",
         "nichollsstate": "nicholls", "saintbonaventure": "stbonaventure", "miamifl": "miami"}


class BoardConflict(ValueError):
    """Two different quotes for the same game/period/market: refuse the whole board."""


# Schools X for which "X State" is a different Division I school (season-2027 schedule).
STATE_TWINS = frozenset(
    "alabama arizona arkansas chicago colorado delaware florida georgia idaho illinois indiana iowa jacksonville "
    "kansas kentucky michigan missouri montana newmexico northdakota northwestern ohio oklahoma oregon portland "
    "sandiego sanfrancisco southcarolina southdakota tennessee texas utah washington".split())

TWINS = ({"miami", "miamioh"}, {"stmarys", "mountstmarys"})      # other schools whose names contain each other


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.replace("…", "")) if not unicodedata.combining(c))
    s = re.sub(r"^\s*#?\d{1,2}\s+", "", s)                  # poll rank printed before the name
    s = re.sub(r"\bst\.?\s*$", "state", s, flags=re.I)     # "Michigan St." is Michigan State, never Michigan
    s = s.lower().replace("…", "").replace("'", "").replace("saint ", "st ").replace("st. ", "st ")
    return re.sub(r"[^a-z0-9]", "", s)


def score(dk, cb):
    """3 exact/alias, 2 DK-truncated prefix, 1 substring (len>=5), 0 none."""
    a, b = norm(dk), norm(cb)
    if dk.endswith("…") and a == b:
        return 0                                              # shown cut off, so the school's name is longer than b
    a = ALIAS.get(a, a)
    if a == b:
        return 3
    if dk.endswith("…") and b.startswith(a):
        return 2
    if any(x == y + "state" and y in STATE_TWINS or {x, y} in TWINS for x, y in ((a, b), (b, a))):
        return 0
    if len(a) >= 5 and (a in b or b in a):
        return 1
    return 0


def find(away, home, lookup):
    """(lookup_game, swapped, n_candidates); None when there is no single best match.

    A substring (1) counts only beside a team that is certain: two loose names are another game at the same hour
    (Georgia @ Tennessee against Georgia Southern @ Tennessee Tech)."""
    def pair(a, b):
        return min(a, b) if max(a, b) >= 2 else 0

    best = []
    for g in lookup:
        s0 = pair(score(away, g["away_cbbd"]), score(home, g["home_cbbd"]))
        s1 = pair(score(away, g["home_cbbd"]), score(home, g["away_cbbd"]))
        if s0:
            best.append((s0, False, g))
        if s1:
            best.append((s1, True, g))
    best.sort(key=lambda x: -x[0])
    if not best or (len(best) > 1 and best[0][0] == best[1][0]):
        return None, None, len(best)
    return best[0][2], best[0][1], 1


def ct_to_utc(date, tm):
    t = datetime.strptime(f"{date} {tm}", "%Y-%m-%d %I:%M %p").replace(tzinfo=ZoneInfo("America/Chicago"))
    return t.astimezone(timezone.utc)


def _sgn(v):
    return v if v.startswith(("-", "+")) else "+" + v


def _mirror(a, b):
    """True when the two teams' spreads are the same number with opposite signs (a misread sign or digit is not)."""
    try:
        return float(a.replace("\u2212", "-")) == -float(b.replace("\u2212", "-"))
    except ValueError:
        return a.strip().upper() == b.strip().upper() and not re.search(r"\d", a)          # both "PK"


def build(date, pages, tt_pages, lookup):
    """pages: [(period, [line rows])]; tt_pages: [(period, [tt rows])]. Returns (rows, audit)."""
    rows, audit, games = [], [], {}
    for per, items in pages:
        for x in items:
            key = f"{x['away']} @ {x['home']}"
            g, swapped, n = find(x["away"], x["home"], lookup)
            if not g:
                audit.append((per, key, f"NO_UNIQUE_CBBD_MATCH({n})"))
                continue
            tip = datetime.fromisoformat(g["tip_utc"].replace("Z", "+00:00"))
            if abs((ct_to_utc(date, x["time_ct"]) - tip).total_seconds()) > TIP_TOLERANCE_S:
                audit.append((per, key, f"TIP_MISMATCH dk {x['time_ct']} CT vs cbbd {g['tip_utc']}"))
                continue
            H, A = g["home_cbbd"], g["away_cbbd"]
            if excluded(H) or excluded(A):
                audit.append((per, key, "OWNER_EXCLUSION"))
                continue
            if swapped and str(g["neutral"]) != "True":
                audit.append((per, key, "HOME_AWAY_DESIGNATION_CONFLICT_NOT_NEUTRAL: withheld"))
                continue
            games[norm(A)] = games[norm(H)] = (H, A, g["tip_utc"])
            sp, tot, ml = x["sp"], x["tot"], x["ml"]
            base = dict(sport="CBB", home=H, away=A, period=per, tip_utc=g["tip_utc"], source="screenshot")
            # sp: [DK-away line, DK-away px, DK-home line, DK-home px]; CBBD home = DK away when swapped
            if sp:
                if not _mirror(sp[0], sp[2]):
                    raise BoardConflict(f"{key} {per}: the two sides' spreads do not mirror {sp[0]} / {sp[2]}")
                h_line, h_px, a_px = (_sgn(sp[0]), sp[1], sp[3]) if swapped else (_sgn(sp[2]), sp[3], sp[1])
                rows.append(dict(base, market="SPREAD", line=h_line, price_a=h_px, price_b=a_px))
            else:
                audit.append((per, key, "SPREAD_NOT_POSTED"))
            if tot:
                if not (tot[0].startswith("O ") and tot[2].startswith("U ") and tot[0][2:] == tot[2][2:]):
                    raise BoardConflict(f"{key} {per}: over/under lines disagree {tot}")
                rows.append(dict(base, market="TOTAL", line=tot[0][2:], price_a=tot[1], price_b=tot[3]))
            else:
                audit.append((per, key, "TOTAL_NOT_POSTED"))
            if ml:
                rows.append(dict(base, market="ML", line="", price_a=ml[0] if swapped else ml[1],
                                 price_b=ml[1] if swapped else ml[0]))
            else:
                audit.append((per, key, "ML_NOT_POSTED"))
            if swapped:
                audit.append((per, key, "NEUTRAL_ORIENTATION_SWAP: prices bound by team identity"))
            audit.append((per, key, f"OK {A} @ {H}"))
    for per, items in tt_pages:
        for t in items:
            k = ALIAS.get(norm(t["team"]), norm(t["team"]))
            hit = [] if t["team"].endswith("…") else [v for kk, v in games.items() if kk == k]
            if not hit:  # exact or alias only: substring fallbacks mis-assign (Louisiana Tech vs Louisiana)
                hit = list({v for v in games.values() if max(score(t["team"], v[0]), score(t["team"], v[1])) == 3})
            if len(hit) != 1:
                audit.append((per, "TT " + t["team"], f"TT_NO_GAME({len(hit)})"))
                continue
            H, A, tip = hit[0]
            sh, sa = score(t["team"], H), score(t["team"], A)
            if sh == sa:
                audit.append((per, "TT " + t["team"], "TT_SIDE_AMBIGUOUS"))
                continue
            rows.append(dict(sport="CBB", home=H, away=A, period=per, market="TT_HOME" if sh > sa else "TT_AWAY",
                             line=t["over"], price_a=t["op"], price_b=t["up"], tip_utc=tip, source="screenshot"))
    seen = {}
    for r in rows:
        k = (r["home"], r["away"], r["period"], r["market"])
        if k in seen and seen[k] != r:
            raise BoardConflict(f"conflicting duplicate quote {k}")
        seen[k] = r
    return list(seen.values()), audit


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", required=True, help="slate date YYYY-MM-DD (America/Chicago)")
    ap.add_argument("--lookup", required=True, help="TSV: away_cbbd, home_cbbd, tip_utc, neutral")
    ap.add_argument("--fg", required=True)
    ap.add_argument("--h1")
    ap.add_argument("--tt")
    ap.add_argument("--tt1h")
    ap.add_argument("--out", required=True, help="board CSV (private: contains prices)")
    ap.add_argument("--audit", required=True)
    a = ap.parse_args(argv)
    load = lambda p: json.load(open(p)) if p else []
    with open(a.lookup) as f:
        lookup = list(csv.DictReader(f, delimiter="\t"))
    rows, audit = build(a.date, [("FG", load(a.fg)), ("1H", load(a.h1))],
                        [("FG", load(a.tt)), ("1H", load(a.tt1h))], lookup)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(rows)
    with open(a.audit, "w") as f:
        json.dump(audit, f, indent=0)
    print(f"{len(rows)} rows; {sum(not x[2].startswith('OK') for x in audit)} non-OK audit entries")


if __name__ == "__main__":
    main()
