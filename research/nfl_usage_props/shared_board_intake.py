"""Private Muse capture -> shared fixture pricing input; preserve every row.

Uses the existing capture converter rather than inventing DK market semantics.
This is structural normalization, not provider authentication.
"""
from collections import defaultdict
from tools import nfl_muse_to_bridge as M
from tools.run_it_bridge import player_key, finite_number


def normalize_capture(rows, *, fixture, roster):
    """Return normalized game/prop rows and indexed held originals."""
    rows = list(rows)
    out = {"games":[],"props":[],"held":[],"attempted":len(rows)}
    eligible = []
    for i, row in enumerate(rows):
        if M.game_teams(row.get("game")) != (fixture["home"],fixture["away"]):
            reason = "FIXTURE_MISMATCH"
        elif str(row.get("book","")).strip().upper() not in ("DK","DRAFTKINGS"):
            reason = "DK_BOOK_UNVERIFIED"
        elif row.get("period","FG") not in ("","FG"):
            reason = "PERIOD_UNSUPPORTED_BY_CAPTURE_CONVERTER"
        else:
            eligible.append((i,row))
            continue
        out["held"].append({"source_index":i,"reason":reason,"input":dict(row)})
    main = [r for _,r in eligible if r.get("market") == "Spread"]
    names = defaultdict(list)
    for team, players in roster.items():
        for pid,(name,_) in players.items():
            names[team,player_key(name)].append(pid)
    candidates = []
    for i, row in eligible:
        def hold(reason):
            out["held"].append({"source_index":i,"reason":reason,"input":dict(row)})
        mk = row.get("market")
        if mk in ("Spread","Alt Spread") and len(main) != 1:
            hold("SPREAD_MAIN_MISSING_OR_AMBIGUOUS"); continue
        # Converter uses a main spread to establish orientation. Do not emit
        # the auxiliary row twice when converting an alternate rung.
        prefix = main if mk == "Alt Spread" else []
        try:
            games,props,_,skips = M.convert(prefix+[row],[])
        except (KeyError,TypeError,AttributeError,ValueError):
            hold("CAPTURE_ROW_INVALID"); continue
        if prefix:
            games = games[1:]
        if len(games)+len(props) != 1:
            hold(next(iter(skips),"UNSUPPORTED_MARKET")); continue
        common = {**fixture,"source_index":i,"book":"DK","capture_input":dict(row)}
        if games:
            result = {**dict(zip(M.G_HDR,games[0])),**common}
            line = result["line"]
            if line != "" and not finite_number(line):
                hold("LINE_INVALID"); continue
            ident = ("game",result["market"],result["period"],result["side"],
                     float(line) if line != "" else "",result["selection"])
            candidates.append(("games",ident,result))
        else:
            result = {**dict(zip(M.P_HDR,props[0])),**common,"period":"FG"}
            pids = names[result["team"],player_key(result["player"])]
            if len(pids) != 1:
                hold("PLAYER_ID_AMBIGUOUS" if pids else "PLAYER_ID_UNRESOLVED"); continue
            result["player_gsis_id"] = pids[0]
            line = result["line"]
            if line != "" and not finite_number(line):
                hold("LINE_INVALID"); continue
            ident = ("prop",result["team"],pids[0],result["market"],result["period"],
                     float(line) if line != "" else "")
            candidates.append(("props",ident,result))
    counts = defaultdict(int)
    for _,ident,_ in candidates:
        counts[ident] += 1
    for section,ident,result in candidates:
        if counts[ident] != 1:
            out["held"].append({"source_index":result["source_index"],"reason":"DUPLICATE_MARKET_IDENTITY",
                                "input":result["capture_input"]})
        else:
            out[section].append(result)
    out["held"].sort(key=lambda r:r["source_index"])
    assert len(out["games"])+len(out["props"])+len(out["held"]) == len(rows)
    return out
