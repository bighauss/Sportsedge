"""Cut tiny REAL excerpts of permissively licensed sources into tests/fixtures/.
Fixtures live OUTSIDE the public repo ($ODDS_DATA_ROOT/fixtures): repo policy
forbids committing original odds.  Unlicensed sources (JDSB123, nflverse, ESPN)
are not excerpted at all; their tests read the local raw cache and skip when absent."""
from __future__ import annotations
import csv, json, shutil
from pathlib import Path
from .adapters._base import RAW
from .adapters import theoddsgap_sample

import os
from .adapters._base import DATA_ROOT
FX = Path(os.environ.get("ODDS_FIXTURES", DATA_ROOT / "fixtures"))   # outside the public repo


def head_csv(src: Path, dst: Path, n: int, keep=None):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, newline="") as f, open(dst, "w", newline="") as g:
        r = csv.reader(f)
        w = csv.writer(g)
        hdr = next(r)
        w.writerow(hdr)
        k = 0
        for row in r:
            if keep and not keep(dict(zip(hdr, row))):
                continue
            w.writerow(row)
            k += 1
            if k >= n:
                break


def main():
    if FX.exists():
        shutil.rmtree(FX)
    # The Odds Gap free sample (CC BY-NC 4.0, attribution: theoddsgap.com): DraftKings + FanDuel NBA rows
    head_csv(Path(theoddsgap_sample.default_path()), FX / "theoddsgap" / "odds-export.csv", 40,
             keep=lambda r: r["sport"] in ("basketball_nba", "americanfootball_nfl") and r["book"] in ("draftkings", "fanduel"))
    # SBRO via finned-tech (MIT): first 5 NFL + 5 NHL games
    for s in ("nfl", "nhl"):
        d = json.load(open(RAW / "github" / "finned-tech_sportsbookreview-scraper" / "data" / f"{s}_archive_10Y.json"))[:5]
        p = FX / "sbro" / f"{s}_archive_10Y.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d))
    # SBR 2H totals via beckettrj (MIT): first 12 rows (6 games, both team rows) with DK prices
    src = sorted((RAW / "github" / "beckettrj_sportsbook-scraper2" / "data").glob("ncaa_2ndhalf_odds_*.csv"))[0]
    head_csv(src, FX / "beckettrj" / src.name, 12, keep=lambda r: r["draftkings_opening_total"] != "")
    # minmaxxxer consensus (CC BY 4.0)
    head_csv(RAW / "hf" / "minmaxxxer" / "nfl-odds-2026" / "nfl_2026_odds.csv", FX / "minmaxxxer" / "nfl-odds-2026" / "nfl_2026_odds.csv", 5)
    # odds-api.io sample (CC BY 4.0, (c) Outlier AS)
    head_csv(RAW / "hf" / "odds-api-io" / "historical-closing-odds-sample" / "closing_odds.csv", FX / "oddsapiio" / "closing_odds.csv", 30,
             keep=lambda r: r["league"] == "NBA")
    # archangel0x01 NFL (MIT): two games' bookmaker rows + games
    b = RAW / "kaggle" / "archangel0x01_nfl-sportsbook-odds-and-results" / "files"
    gid = set()
    with open(b / "bookmaker_odds.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["bookmaker"] == "DraftKings" and r["price_type"] == "close":
                gid.add(r["game_id"])
            if len(gid) >= 2:
                break
    head_csv(b / "bookmaker_odds.csv", FX / "archangel_nfl" / "bookmaker_odds.csv", 400, keep=lambda r: r["game_id"] in gid)
    head_csv(b / "games.csv", FX / "archangel_nfl" / "games.csv", 5, keep=lambda r: r["game_id"] in gid)
    # cviaxmiwnptr NBA (CC0): rows from each provenance era
    src = RAW / "kaggle" / "cviaxmiwnptr_nba-betting-data-october-2007-to-june-2024" / "files" / "nba_2008-2026.csv"
    rows = list(csv.DictReader(open(src, newline="")))
    pick = rows[:3] + [r for r in rows if "2024-01-01" <= r["date"]][:3] + [r for r in rows if r["date"] >= "2025-10-21"][:3]
    p = FX / "cviax" / "nba_2008-2026.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="") as g:
        w = csv.DictWriter(g, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(pick)
    # PropLine props (CC BY 4.0)
    head_csv(RAW / "kaggle" / "andyt338_graded-player-props-mlb-nfl-23-sportsbooks" / "files" / "nfl_graded_props_14d.csv",
             FX / "propline" / "nfl_graded_props_14d.csv", 40)
    (FX / "ATTRIBUTION.md").write_text(
        "Real excerpts used only as adapter test fixtures (kept outside the repo).\n\n"
        "- theoddsgap/: The Odds Gap free sample week, https://theoddsgap.com (CC BY-NC 4.0 per its HF mirror).\n"
        "- sbro/: finned-tech/sportsbookreview-scraper data (MIT), originally sportsbookreviewsonline.com.\n"
        "- beckettrj/: beckettrj/sportsbook-scraper2 data (MIT), originally sportsbookreview.com.\n"
        "- minmaxxxer/: huggingface.co/datasets/minmaxxxer (CC BY 4.0).\n"
        "- oddsapiio/: huggingface.co/datasets/odds-api-io/historical-closing-odds-sample, (c) Outlier AS, CC BY 4.0.\n"
        "- archangel_nfl/: kaggle.com/datasets/archangel0x01/nfl-sportsbook-odds-and-results (MIT, uploader-asserted).\n"
        "- cviax/: kaggle.com/datasets/cviaxmiwnptr/nba-betting-data-october-2007-to-june-2024 (CC0).\n"
        "- propline/: kaggle.com/datasets/andyt338/graded-player-props-mlb-nfl-23-sportsbooks (CC BY 4.0, PropLine).\n")
    print("fixtures written to", FX)


if __name__ == "__main__":
    main()
