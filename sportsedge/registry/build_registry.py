"""Builds market_registry.csv: owner's DraftKings master market inventory (Dec 13 2026), one row per
(sport, section, family) with an explicit coverage status. Statuses reflect repo state as checked Dec 13;
anything not verified against code is NO_MODEL or carries 'unverified' in the note. PAPER / 0u."""
import csv, sys
from pathlib import Path

STATUSES = ("SUPPORTED", "PARTIAL", "NO_MODEL", "NO_GRADER", "NOT_CAPTURED", "NOT_OFFERED", "RESEARCH_ONLY",
            "VALIDATED", "JURISDICTION_RESTRICTED", "OWNER_EXCLUDED", "PARLAY_ONLY")

INV = {
 "NFL": {
  "game": ["Moneyline", "Point spread", "Alternate spreads", "Game total", "Alternate game totals", "Team totals",
           "Alternate team totals", "Winning margin", "Exact score", "Regulation three-way result", "Odd/even scoring",
           "Highest-scoring half", "Highest-scoring quarter", "Overtime yes/no", "Either team to reach X points",
           "Both teams to reach X points", "Race to X points", "Halftime/full-time result", "Team to win both halves",
           "Spread coverage in both halves"],
  "period (halves, quarters)": ["Moneyline", "Three-way winner", "Spread", "Alternate spread", "Total", "Alternate total",
           "Team totals", "Alternate team totals", "Winning margin", "Scoring specials", "Player period props"],
  "passing props": ["Passing yards", "Passing touchdowns", "Passing attempts", "Completions", "Interceptions thrown",
           "Longest completion", "Yards on first completion", "Alternate passing yards", "Alternate passing touchdowns",
           "Alternate completions", "Alternate passing attempts"],
  "rushing props": ["Rushing yards", "Rushing attempts", "Rushing touchdowns", "Longest rush", "Yards on first attempt",
           "Alternate rushing yards", "Alternate rushing attempts"],
  "receiving props": ["Receiving yards", "Receptions", "Receiving touchdowns", "Longest reception",
           "Yards on first reception", "Alternate receiving yards", "Alternate receptions"],
  "combined player props": ["Passing + rushing yards", "Rushing + receiving yards", "Combined touchdowns",
           "Multiple-player combined yards", "Multiple-player combined receptions", "Player statistical head-to-head",
           "Game statistical leaders", "Player performance combinations"],
  "touchdown": ["Anytime touchdown", "First touchdown", "Last touchdown", "Multiple touchdowns", "First team touchdown",
           "Touchdown in a specified half or quarter", "Defensive/special teams touchdown",
           "Touchdown scorer and game result combinations", "Total touchdowns", "Team touchdowns",
           "Passing, rushing and receiving touchdown specials"],
  "defensive props": ["Sacks", "Solo tackles", "Assisted tackles", "Tackles + assists", "Defensive interceptions",
           "Defensive touchdowns", "Forced fumbles and fumble recoveries"],
  "kicking and special teams": ["Field goals made", "Longest field goal", "Extra points", "Kicking points", "Punts",
           "Longest punt", "Return yards", "Kickoff and punt return touchdowns"],
  "team, drive and play": ["Total offensive yards", "Team passing yards", "Team rushing yards", "First scoring team",
           "First scoring method", "First drive outcome", "Drive result", "Drive yards", "Next score", "Next touchdown",
           "Next play result", "First downs", "Turnovers", "Longest scoring play", "Longest fourth-down conversion"],
  "futures": ["Super Bowl winner", "Conference winner", "Division winner", "Regular-season win totals",
           "Playoff qualification", "Playoff seeding", "MVP", "Offensive/defensive player of the year",
           "Offensive/defensive rookie of the year", "Coach of the year", "Comeback player of the year",
           "Season statistical leaders", "Season-long player totals"]},
 "CFB": {
  "game and period": ["Full-game moneyline", "Spread", "Alternate spread", "Total", "Alternate total", "Team totals",
           "Alternate team totals", "First-half spread", "First-half total", "First-half moneyline", "First-half team totals",
           "Second-half markets", "Quarter markets", "Three-way period winners", "Exact score", "Winning margin",
           "Highest-scoring half", "Highest-scoring quarter", "Race to points", "Odd/even totals",
           "Halftime/full-time result", "Overtime specials"],
  "player props": ["Passing yards", "Passing touchdowns", "Passing attempts", "Completions", "Interceptions",
           "Longest completion", "Rushing yards", "Rushing attempts", "Rushing touchdowns", "Longest rush",
           "Receiving yards", "Receptions", "Receiving touchdowns", "Longest reception",
           "Combined rushing and receiving yards", "Combined passing and rushing yards", "Alternate player-stat thresholds",
           "Player head-to-head and statistical leaders"],
  "scoring and team specials": ["Anytime touchdown scorer", "First touchdown scorer", "Last touchdown scorer",
           "Multiple touchdowns", "Team touchdowns", "Total touchdowns", "Team passing yards", "Team rushing yards",
           "Total offensive yards", "Combined team statistics", "Either-team statistical thresholds", "First drive",
           "First scoring play", "Scoring method", "Field goals", "Defensive and special teams scoring"],
  "live": ["Live game lines", "Live period lines", "Live touchdown scorers", "Live drive outcomes", "Live play outcomes",
           "Next scoring team"],
  "futures": ["National championship winner", "Conference championship winner", "College Football Playoff qualification",
           "Regular-season win totals", "Conference win totals", "Heisman Trophy", "Other individual awards",
           "Bowl winners", "Season statistical leaders"]},
 "CBB": {
  "full game": ["Moneyline", "Point spread", "Alternate spreads", "Game total", "Alternate game totals",
           "Home team total", "Away team total", "Alternate team totals", "Both teams' scoring thresholds",
           "Winning margin", "Exact score", "Odd/even points", "Overtime yes/no"],
  "first half": ["Moneyline", "Three-way winner", "Spread", "Alternate spreads", "Total", "Alternate totals",
           "Home team total", "Away team total", "Alternate team totals"],
  "second half": ["Moneyline", "Three-way winner", "Spread", "Alternate spreads", "Total", "Alternate totals",
           "Home team total", "Away team total", "Alternate team totals"],
  "half combinations": ["Team to win both halves", "Spread coverage in both halves", "Highest-scoring half",
           "Halftime/full-time result"],
  "player props": ["Points", "Rebounds", "Assists", "Three-pointers made", "Steals", "Blocks", "Turnovers",
           "Points + rebounds", "Points + assists", "Rebounds + assists", "Points + rebounds + assists",
           "Steals + blocks", "Double-double", "Triple-double", "Alternate points", "Alternate rebounds",
           "Alternate assists", "Alternate three-pointers", "First-half player statistics"],
  "specialty": ["First basket scorer", "First team basket scorer", "First scoring method", "Race to X points",
           "Highest-scoring player", "Most rebounds", "Most assists", "Player head-to-head",
           "Combined player performance", "Player performance and team result", "Team three-pointers",
           "Combined team three-pointers"],
  "futures": ["NCAA national championship", "Final Four qualification", "Elite Eight qualification",
           "Sweet Sixteen qualification", "Conference championship", "Conference tournament championship",
           "Tournament region winner", "Tournament advancement", "National player of the year",
           "Tournament most outstanding player"]},
 "MLB": {
  "full game": ["Moneyline", "Run line", "Alternate run lines", "Game total runs", "Alternate totals", "Team totals",
           "Alternate team totals", "Winning margin", "Exact score", "Total hits", "Team hits", "Total home runs",
           "Team home runs", "Total strikeouts", "Extra innings yes/no", "Odd/even runs"],
  "innings": ["First-inning run (YRFI/NRFI)", "First-inning winner", "First-inning team total", "First-inning total runs",
           "First-inning three-way moneyline", "First three innings", "First five innings moneyline",
           "First five innings total", "First seven innings", "Individual inning winner", "Individual inning totals",
           "Individual inning team totals", "Alternate inning lines", "First five innings three-way result"],
  "batter props": ["Hits", "Total bases", "Home runs", "Runs scored", "Runs batted in", "Singles", "Doubles",
           "Triples", "Walks", "Strikeouts", "Stolen bases", "Hits + runs + RBIs", "Multiple hits",
           "Multiple home runs", "Alternate total bases", "Alternate RBIs", "Alternate hits",
           "Batter hit in a specified inning", "Batter plate appearance result", "Batter head-to-head"],
  "pitcher props": ["Strikeouts", "Alternate strikeouts", "Pitching outs recorded", "Innings pitched", "Hits allowed",
           "Earned runs allowed", "Walks allowed", "Home runs allowed", "Total pitches", "Pitcher to record a win",
           "First-inning strikeouts", "First-five-inning pitching statistics", "Pitcher head-to-head",
           "Combined pitcher strikeouts"],
  "game specials": ["First team to score", "First player to score", "First home run", "Last home run",
           "Either batter to record a home run", "Combined batter statistics", "Both players to record a hit",
           "Both teams to score X runs", "Race to X runs", "Grand slam", "No-hitter", "Perfect game"],
  "futures": ["World Series winner", "American League winner", "National League winner", "Division winner",
           "Regular-season win totals", "Playoff qualification", "Series winner", "Series correct score", "MVP",
           "Cy Young", "Rookie of the year", "Manager of the year", "Home run leader", "Strikeout leader",
           "Batting champion", "Season-long player statistics"]},
 "PGA": {
  "tournament": ["Outright winner", "Winner excluding specified golfers", "Top 5", "Top 10", "Top 20", "Top 30",
           "Top 40", "Other finishing-position thresholds", "Exact finishing position", "Finishing position over/under",
           "Winning score", "Winning margin", "Playoff yes/no", "Wire-to-wire winner", "Make the cut", "Miss the cut",
           "Cut-line score", "First-round leader", "Individual round leader"],
  "tournament matchups": ["Two-ball matchup", "Three-ball matchup", "Tournament head-to-head", "Tournament group winner",
           "Tournament matchup handicap", "Top nationality", "Top regional player", "Top amateur",
           "Best finishing position within a group"],
  "round": ["Round winner", "Round leader", "Top round finish", "Round matchup", "Round three-ball", "Round scoring total",
           "Round score over/under", "Birdies", "Bogeys", "Eagles", "Pars", "Birdies or better", "Bogeys or worse",
           "Fairways hit", "Greens in regulation", "Putts", "Driving distance", "Hole-in-one", "Round statistical leaders"],
  "hole": ["Hole winner", "Hole matchup", "Hole score", "Hole birdie or better", "Hole par", "Hole bogey or worse",
           "Hole hole-in-one", "Individual hole specials", "Multi-hole scoring totals"],
  "futures": ["Masters winner", "PGA Championship winner", "U.S. Open winner", "Open Championship winner",
           "FedEx Cup winner", "Ryder Cup winner", "Major championship wins", "Multiple major wins", "Grand Slam",
           "Season tournament wins", "Player of the year", "Qualification markets"]},
}

CBB_FG = "models/cbb/cbb_run_it.py (frozen FG engine; unvalidated)"
C1H = "models/cbb/cbb_c1h_shadow.py (frozen C1H; on card by owner ruling, unvalidated)"
CFB = "frozen CFB engine (H1_SHARE 0.5); unvalidated"
NFL_GL = "frozen r5 lane experimental card; validated card weight 0"
MLB = "models/mlb/sportsedge_mlb_model.py (existing code, not audited this session; offseason)"
PGA = "models/pga/tournament_sim.py (existing code, not audited this session)"
D2 = "research/nfl_drive_sim/d2_board.py (D2 drive sim; unvalidated)"
U1 = "research/nfl_usage_props/cli.py (U1 usage projections; unvalidated)"
ALT = "owner ruling Dec 13: alts/long odds for parlays and SGP only, not the straight card"
STATE = {
 ("CBB", "full game", "Moneyline"): ("SUPPORTED", CBB_FG, "owner band -179..+199; Illinois games off card"),
 ("CBB", "full game", "Point spread"): ("SUPPORTED", CBB_FG, "Illinois games off card"),
 ("CBB", "full game", "Game total"): ("SUPPORTED", CBB_FG, ""),
 ("CBB", "full game", "Home team total"): ("SUPPORTED", CBB_FG, ""),
 ("CBB", "full game", "Away team total"): ("SUPPORTED", CBB_FG, ""),
 ("CBB", "full game", "Alternate spreads"): ("PARLAY_ONLY", CBB_FG, ALT),
 ("CBB", "full game", "Alternate game totals"): ("PARLAY_ONLY", CBB_FG, ALT),
 ("CBB", "full game", "Alternate team totals"): ("PARLAY_ONLY", CBB_FG, ALT),
 **{("CBB", "first half", m): ("SUPPORTED", C1H, "1H ML assumes tied half pushes" if m == "Moneyline" else "")
    for m in ("Moneyline", "Spread", "Total", "Home team total", "Away team total")},
 **{("CBB", "first half", m): ("NO_MODEL", "", "C1H only accepts main SPREAD/TOTAL/TT_HOME/TT_AWAY/ML")
    for m in ("Alternate spreads", "Alternate totals", "Alternate team totals")},
 **{("CBB", "second half", m): ("RESEARCH_ONLY", "models/cbb/cbbd_half_evidence.py (H2 expected scores, no variance)", "no price")
    for m in ("Spread", "Total", "Home team total", "Away team total")},
 ("CFB", "game and period", "Full-game moneyline"): ("SUPPORTED", CFB, ""),
 ("CFB", "game and period", "Spread"): ("SUPPORTED", CFB, ""),
 ("CFB", "game and period", "Total"): ("SUPPORTED", CFB, ""),
 ("CFB", "game and period", "First-half spread"): ("SUPPORTED", CFB, ""),
 ("CFB", "game and period", "First-half total"): ("SUPPORTED", CFB, ""),
 ("CFB", "game and period", "Team totals"): ("SUPPORTED", CFB, "full-game home/away only; requires both DK prices"),
 ("CFB", "game and period", "First-half team totals"): ("NOT_CAPTURED", "", "absent from retained DK Dec 5-11 captures; no RUN IT pricing path"),
 ("CFB", "game and period", "Alternate spread"): ("NO_MODEL", "", "RUN IT has no alternate spread ladder pricer"),
 ("CFB", "game and period", "Alternate total"): ("NO_MODEL", "", "RUN IT has no alternate total ladder pricer"),
 **{("NFL", "game", m): ("RESEARCH_ONLY", NFL_GL, "") for m in ("Moneyline", "Point spread", "Game total", "Team totals")},
 **{("NFL", s, m): ("RESEARCH_ONLY", "research/nfl_props_two_sided/p2s_window.py (P2S-1 window)", "unverified family list")
    for s, m in (("passing props", "Passing yards"), ("rushing props", "Rushing yards"), ("receiving props", "Receiving yards"),
                 ("receiving props", "Receptions"), ("touchdown", "Anytime touchdown"))},
 ("NFL", "touchdown", "Anytime touchdown"): ("RESEARCH_ONLY", "research/nfl_props_two_sided/p2s_window.py (P2S-1 window)",
                                            "unverified; no +250 cap (owner)"),
 **{("MLB", s, m): ("RESEARCH_ONLY", MLB, "") for s, m in (
    ("full game", "Moneyline"), ("full game", "Run line"), ("full game", "Game total runs"), ("full game", "Team totals"),
    ("innings", "First-inning run (YRFI/NRFI)"), ("innings", "First five innings moneyline"),
    ("innings", "First five innings total"), ("pitcher props", "Strikeouts"), ("pitcher props", "Pitching outs recorded"),
    ("batter props", "Hits"), ("batter props", "Total bases"), ("batter props", "Home runs"))},
 **{("CBB", "player props", m): ("RESEARCH_ONLY", "research/cbb_player_props (CP1)", "owner: CBB props priced (Dec 13)")
    for m in ("Points", "Rebounds", "Assists", "Three-pointers made", "Steals", "Blocks", "Turnovers",
              "Points + rebounds", "Points + assists", "Rebounds + assists", "Points + rebounds + assists",
              "Steals + blocks", "Double-double", "Triple-double")},
 **{("NFL", sec, f): ("RESEARCH_ONLY", D2, "experimental (owner: all NFL priced Dec 13)") for sec, f in (
    ("game", "Winning margin"), ("game", "Exact score"), ("game", "Regulation three-way result"),
    ("game", "Odd/even scoring"), ("game", "Highest-scoring half"), ("game", "Highest-scoring quarter"),
    ("game", "Overtime yes/no"), ("game", "Either team to reach X points"), ("game", "Both teams to reach X points"),
    ("game", "Race to X points"), ("game", "Halftime/full-time result"), ("game", "Team to win both halves"),
    ("game", "Spread coverage in both halves"),
    ("period (halves, quarters)", "Moneyline"), ("period (halves, quarters)", "Three-way winner"),
    ("period (halves, quarters)", "Spread"), ("period (halves, quarters)", "Total"),
    ("period (halves, quarters)", "Team totals"), ("period (halves, quarters)", "Winning margin"),
    ("team, drive and play", "Total offensive yards"), ("team, drive and play", "Team passing yards"),
    ("team, drive and play", "Team rushing yards"), ("team, drive and play", "First scoring team"),
    ("team, drive and play", "First scoring method"), ("team, drive and play", "First downs"),
    ("team, drive and play", "Turnovers"), ("kicking and special teams", "Field goals made"),
    ("kicking and special teams", "Longest field goal"), ("kicking and special teams", "Punts"),
    ("touchdown", "Total touchdowns"), ("touchdown", "Team touchdowns"),
    ("touchdown", "Defensive/special teams touchdown"))},
 ("NFL", "touchdown", "First team touchdown"): ("RESEARCH_ONLY", D2,
     "first_td_team home/away/none; not a first player scorer or evidence of live capture"),
 **{("NFL", sec, f): ("PARLAY_ONLY", D2, ALT) for sec, f in (
    ("game", "Alternate spreads"), ("game", "Alternate game totals"), ("game", "Alternate team totals"),
    ("period (halves, quarters)", "Alternate spread"), ("period (halves, quarters)", "Alternate total"),
    ("period (halves, quarters)", "Alternate team totals"))},
 **{("NFL", sec, f): ("RESEARCH_ONLY", U1, "experimental (owner: all NFL priced Dec 13)") for sec, f in (
    ("passing props", "Passing touchdowns"), ("passing props", "Passing attempts"), ("passing props", "Completions"),
    ("passing props", "Interceptions thrown"), ("rushing props", "Rushing attempts"),
    ("rushing props", "Rushing touchdowns"), ("receiving props", "Receiving touchdowns"),
    ("combined player props", "Passing + rushing yards"), ("combined player props", "Rushing + receiving yards"),
    ("touchdown", "Multiple touchdowns"))},
 **{("NFL", sec, f): ("PARLAY_ONLY", U1, ALT) for sec, f in (
    ("passing props", "Alternate passing yards"), ("passing props", "Alternate passing touchdowns"),
    ("passing props", "Alternate completions"), ("passing props", "Alternate passing attempts"),
    ("rushing props", "Alternate rushing yards"), ("rushing props", "Alternate rushing attempts"),
    ("receiving props", "Alternate receiving yards"), ("receiving props", "Alternate receptions"))},
 **{("PGA", "tournament", m): ("RESEARCH_ONLY", PGA, "") for m in ("Outright winner", "Top 5", "Top 10", "Top 20", "Make the cut")},
}
HEADER = ["sport", "section", "family", "alternate", "status", "model", "note"]


def rows():
    out = []
    for sport, secs in INV.items():
        for sec, fams in secs.items():
            for f in fams:
                st, model, note = STATE.get((sport, sec, f), ("NO_MODEL", "", ""))
                if sec in ("live",) or f.startswith("Live"):
                    st, note = ("NOT_CAPTURED", "live markets: no live capture path") if st == "NO_MODEL" else (st, note)
                if sec == "futures" and st == "NO_MODEL":
                    st, note = "NOT_CAPTURED", "futures: no capture path"
                out.append({"sport": sport, "section": sec, "family": f,
                            "alternate": "yes" if f.lower().startswith("alternate") else "no",
                            "status": st, "model": model, "note": note})
    return out


def write(path):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, HEADER, lineterminator="\n"); w.writeheader(); w.writerows(rows())


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("market_registry.csv"))
