#!/usr/bin/env python3
"""Haslametrics vs Torvik divergence check (FLAGGING ONLY — no pricing use).

For each game on today's captured CBB slate, computes the home-team implied
margin under each ratings system from adjusted offensive/defensive efficiency
and tempo:

    margin_home = ((OE_home - DE_home) - (OE_away - DE_away)) * poss/100 + HCA
    poss        = (tempo_home + tempo_away) / 2      (each system's own tempo)
    HCA         = 2.0819 (frozen program value, added identically to both
                  systems, so it cannot create or hide a divergence)

Flags games where |margin_torvik - margin_hasla| >= 5.0 points.

Inputs (defaults, all overridable):
  --torvik  lane_intakes/torvik_morning/<date>.csv
  --hasla   lane_intakes/haslametrics_morning/<date>.csv
  --slate   captures_<yyyymmdd>/cbb_lines_<yyyymmdd>_morning.csv
Output: stdout table + lane_intakes/haslametrics_morning/<date>_divergence.csv
"""
import argparse
import csv
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HCA = 2.0819
FLAG_AT = 5.0

ALIASES = {
    "uconn": "connecticut",
    "liu": "long island",
    "siu edwardsville": "siue",
    "ut arlington": "texas arlington",
    "ut rio grande valley": "utrgv",
    "texas rio grande valley": "utrgv",
    "umass": "massachusetts",
    "pitt": "pittsburgh",
    "ole miss": "mississippi",
    "byu": "brigham young",
    "unc": "north carolina",
    "nc state": "north carolina state",
    "unlv": "nevada las vegas",
    "fiu": "florida international",
    "fau": "florida atlantic",
    "ucf": "central florida",
    "smu": "southern methodist",
    "tcu": "texas christian",
    "lsu": "louisiana state",
    "usc": "southern california",
    "ucla": "california los angeles",
    "saint johns": "st johns",
    "st johns": "st johns",
    "saint marys": "st marys",
    "mount st marys": "mt st marys",
    "texas am corpus christi": "texas am corpus christi",
    "amcc": "texas am corpus christi",
    "east tennessee state": "east tennessee state",
    "etsu": "east tennessee state",
    # Haslametrics abbreviated forms (after generic expansion)
    "abil christian": "abilene christian",
    "cent conn state": "central connecticut",
    "central conn state": "central connecticut",
    "coast carolina": "coastal carolina",
    "w carolina": "western carolina",
    "s carolina state": "south carolina state",
    "n dakota state": "north dakota state",
    "s dakota state": "south dakota state",
    "miss valley state": "mississippi valley state",
    "se louisiana": "southeastern louisiana",
    "se missouri state": "southeast missouri state",
    "nw state": "northwestern state",
    "grambling state": "grambling",
    "kennesaw state": "kennesaw",
    "jacksonville state": "jacksonville state",
    "long island": "long island",
    "liu brooklyn": "long island",
    "utah valley state": "utah valley",
    "chicago state": "chicago state",
    "coppin state": "coppin state",
    "delaware state": "delaware state",
    "morgan state": "morgan state",
    "norfolk state": "norfolk state",
    "savannah state": "savannah state",
    "alabama state": "alabama state",
    "alcorn state": "alcorn state",
    "arkansas pine bluff": "arkansas pine bluff",
    "prairie view am": "prairie view",
    "texas southern": "texas southern",
    "southern": "southern",
    "southern university": "southern",
    "umkc": "kansas city",
    "kansas city": "kansas city",
    "illinois chicago": "uic",
    "uic": "uic",
    "siu": "southern illinois",
    "southern illinois": "southern illinois",
    "siue": "siu edwardsville",
    "w illinois": "western illinois",
    "e illinois": "eastern illinois",
    "e kentucky": "eastern kentucky",
    "w kentucky": "western kentucky",
    "n iowa": "northern iowa",
    "n colorado": "northern colorado",
    "n arizona": "northern arizona",
    "n kentucky": "northern kentucky",
    "s utah": "southern utah",
    "s indiana": "southern indiana",
    "e washington": "eastern washington",
    "w michigan": "western michigan",
    "e michigan": "eastern michigan",
    "cent michigan": "central michigan",
    "s alabama": "south alabama",
    "s florida": "south florida",
    "s mississippi": "southern miss",
    "southern mississippi": "southern miss",
    "w virginia": "west virginia",
    "georgia state": "georgia state",
    "georgia southern": "georgia southern",
    "florida am": "florida am",
    "bethune cookman": "bethune cookman",
    "texas am commerce": "east texas am",
    "louisiana monroe": "louisiana monroe",
    "ulm": "louisiana monroe",
    "louisiana lafayette": "louisiana",
    "ull": "louisiana",
    "middle tennessee state": "middle tennessee",
    "mtsu": "middle tennessee",
    "western carolina": "western carolina",
    "east carolina": "east carolina",
    "coastal carolina": "coastal carolina",
    "appalachian state": "appalachian state",
    "app state": "appalachian state",
    # Round 2 (from Dec 12 2026 live unmatched report)
    "uri": "rhode island",
    "unh": "new hampshire",
    "uncg": "unc greensboro",
    "g washington": "george washington",
    "boston u": "boston university",
    "tarleton": "tarleton state",
    "texas a&m cc": "a&m corpus christi",
    "texas a&m corpus chris": "a&m corpus christi",
    "pv a&m": "prairie view",
    "prairie view a&m": "prairie view",
    "miami fl": "miami",
    "sam houston state": "sam houston",
    "csu fullerton": "cal state fullerton",
    "cal st fullerton": "cal state fullerton",
    "csu northridge": "cal state northridge",
    "cal st northridge": "cal state northridge",
    "csun": "cal state northridge",
    "ucsb": "uc santa barbara",
    "st thomas mn": "st thomas",
    "albany ny": "albany",
    "la tech": "louisiana tech",
    "fort wayne": "purdue fort wayne",
    "tenn tech": "tennessee tech",
    "nc a&t": "north carolina a&t",
    "se missouri state": "southeast missouri state",
    "southern illinois": "southern illinois",
    "northern illinois": "northern illinois",
    "eastern washington": "eastern washington",
    "western carolina ": "western carolina",
    "central arkansas": "central arkansas",
    "georgia southern": "georgia southern",
    "ul monroe": "louisiana monroe",
    "usf": "south florida",
}


def norm(name: str) -> str:
    n = name.strip().lower()
    n = re.sub(r"^\d+\s+", "", n)            # strip DK rank prefix ("15 Indiana")
    n = n.replace(".", "").replace("'", "").replace("-", " ")
    n = n.replace("(", "").replace(")", "")
    n = re.sub(r"\s+", " ", n).strip()
    # Haslametrics abbreviation style -> Torvik/DK style
    n = re.sub(r"\bst$", "state", n)         # "appalachian st" -> "appalachian state"
    n = n.replace("mt st", "mount st")       # "mt st marys" -> "mount st marys"
    n = re.sub(r"^saint ", "st ", n)         # "saint bonaventure" -> "st bonaventure"
    n = re.sub(r"^cent ", "central ", n)     # "cent arkansas" -> "central arkansas"
    n = re.sub(r"^ga ", "georgia ", n)       # "ga southern" -> "georgia southern"
    n = re.sub(r"^n ", "northern ", n)       # "n illinois" -> "northern illinois"
    n = re.sub(r"^s ", "southern ", n)       # "s illinois" -> "southern illinois"
    n = re.sub(r"^e ", "eastern ", n)        # "e washington" -> "eastern washington"
    n = re.sub(r"^w ", "western ", n)        # "w carolina" -> "western carolina"
    n = ALIASES.get(n, n)
    return n


def load_ratings(path: Path, oe: str, de: str, tempo: str):
    out = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            out[norm(r["team"])] = (float(r[oe]), float(r[de]), float(r[tempo]), r["team"])
    return out


def implied_margin(sys_ratings, away_key, home_key):
    if away_key not in sys_ratings or home_key not in sys_ratings:
        return None
    aoe, ade, at, _ = sys_ratings[away_key]
    hoe, hde, ht, _ = sys_ratings[home_key]
    poss = (at + ht) / 2.0
    return ((hoe - hde) - (aoe - ade)) * poss / 100.0 + HCA


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("date", help="YYYY-MM-DD")
    ap.add_argument("--torvik")
    ap.add_argument("--hasla")
    ap.add_argument("--slate")
    args = ap.parse_args()
    date = args.date
    ymd = date.replace("-", "")
    torvik_path = Path(args.torvik) if args.torvik else BASE / "lane_intakes" / "torvik_morning" / f"{date}.csv"
    hasla_path = Path(args.hasla) if args.hasla else BASE / "lane_intakes" / "haslametrics_morning" / f"{date}.csv"
    slate_path = Path(args.slate) if args.slate else BASE / f"captures_{ymd}" / f"cbb_lines_{ymd}_morning.csv"
    for p in (torvik_path, hasla_path, slate_path):
        if not p.exists():
            print(f"FAIL: missing input {p}")
            return 1
    torvik = load_ratings(torvik_path, "adjoe", "adjde", "adjt")
    hasla = load_ratings(hasla_path, "adj_oe", "adj_de", "pace")
    games = []
    seen = set()
    with slate_path.open() as f:
        for r in csv.DictReader(f):
            g = (r.get("game") or "").strip()
            if " @ " in g and g not in seen:
                seen.add(g)
                away, home = g.split(" @ ", 1)
                games.append((away.strip(), home.strip()))
    rows, unmatched = [], []
    for away, home in games:
        ak, hk = norm(away), norm(home)
        mt = implied_margin(torvik, ak, hk)
        mh = implied_margin(hasla, ak, hk)
        if mt is None or mh is None:
            unmatched.append(f"{away} @ {home} (torvik={'ok' if mt is not None else 'MISS'}, hasla={'ok' if mh is not None else 'MISS'})")
            continue
        rows.append({
            "game": f"{away} @ {home}",
            "torvik_home_margin": round(mt, 1),
            "hasla_home_margin": round(mh, 1),
            "divergence": round(abs(mt - mh), 1),
            "flag": "FLAG" if abs(mt - mh) >= FLAG_AT else "",
        })
    rows.sort(key=lambda r: -r["divergence"])
    out_path = BASE / "lane_intakes" / "haslametrics_morning" / f"{date}_divergence.csv"
    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["game", "torvik_home_margin", "hasla_home_margin", "divergence", "flag"])
        w.writeheader()
        w.writerows(rows)
    flags = [r for r in rows if r["flag"]]
    print(f"Slate games: {len(games)} | matched both systems: {len(rows)} | unmatched: {len(unmatched)} | flags (>={FLAG_AT}): {len(flags)}")
    print(f"{'GAME':52} {'TORVIK':>7} {'HASLA':>7} {'DIVERG':>7}")
    for r in flags:
        print(f"{r['game'][:52]:52} {r['torvik_home_margin']:>7} {r['hasla_home_margin']:>7} {r['divergence']:>7}  FLAG")
    if unmatched:
        print("\nUnmatched (name resolution):")
        for u in unmatched:
            print("  " + u)
    print(f"\nFull table -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
