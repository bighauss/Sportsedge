"""Add pregame-knowable context to games_espn.jsonl -> games_v22.jsonl (research only).
Fields added (all from schedule/venue facts or PAST box scores; nothing from the game being predicted):
  venue_state, home_state_home/away (modal state of each team's non-neutral home games in that season, a static fact),
  rest_home/rest_away (days since the team's previous game, capped 10; None if first game),
  travel_km_away / travel_km_home: APPROXIMATE great-circle distance between the team's home-state centroid and the
    venue-state centroid (state-centroid PROXY, not true travel),
  poss40: game possessions per 40 min from this game's box score (TARGET for the tempo model only; never a feature for
    its own game).
Box score sources: ESPN summary box scores (cached)."""
import json, glob, os, math, collections, sys
from datetime import date

# approximate geographic centroids (lat, lon) of US states + DC; proxy only
C = {"AL":(32.8,-86.8),"AK":(64.2,-149.5),"AZ":(34.3,-111.7),"AR":(34.9,-92.4),"CA":(37.2,-119.5),"CO":(39.0,-105.5),
"CT":(41.6,-72.7),"DE":(39.0,-75.5),"DC":(38.9,-77.0),"FL":(28.6,-82.4),"GA":(32.7,-83.4),"HI":(20.8,-156.3),"ID":(44.4,-114.6),
"IL":(40.0,-89.2),"IN":(39.9,-86.3),"IA":(42.1,-93.5),"KS":(38.5,-98.4),"KY":(37.5,-85.3),"LA":(31.1,-92.0),"ME":(45.4,-69.2),
"MD":(39.0,-76.8),"MA":(42.3,-71.8),"MI":(44.3,-85.4),"MN":(46.3,-94.3),"MS":(32.7,-89.7),"MO":(38.4,-92.5),"MT":(47.0,-109.6),
"NE":(41.5,-99.8),"NV":(39.3,-116.6),"NH":(43.7,-71.6),"NJ":(40.2,-74.7),"NM":(34.4,-106.1),"NY":(42.9,-75.5),"NC":(35.6,-79.4),
"ND":(47.5,-100.5),"OH":(40.3,-82.8),"OK":(35.6,-97.5),"OR":(43.9,-120.6),"PA":(40.9,-77.8),"RI":(41.7,-71.5),"SC":(33.9,-80.9),
"SD":(44.4,-100.2),"TN":(35.9,-86.4),"TX":(31.5,-99.3),"UT":(39.3,-111.7),"VT":(44.1,-72.7),"VA":(37.5,-78.9),"WA":(47.4,-120.5),
"WV":(38.6,-80.6),"WI":(44.6,-89.9),"WY":(43.0,-107.6),"PR":(18.2,-66.5)}

def km(a, b):
    if a not in C or b not in C: return None
    (la1, lo1), (la2, lo2) = C[a], C[b]
    p = math.pi / 180
    h = math.sin((la2-la1)*p/2)**2 + math.cos(la1*p)*math.cos(la2*p)*math.sin((lo2-lo1)*p/2)**2
    return 2 * 6371 * math.asin(math.sqrt(h))

def poss(st):
    fga = float(st["fieldGoalsMade-fieldGoalsAttempted"].split("-")[1]); fta = float(st["freeThrowsMade-freeThrowsAttempted"].split("-")[1])
    orb = float(st["offensiveRebounds"]); to = float(st.get("totalTurnovers") or st.get("turnovers"))
    return fga - orb + to + 0.475 * fta

def main(games_path, raw, box_dirs, out_path):
    rows = [json.loads(l) for l in open(games_path)]
    venue = {}
    for f in glob.glob(f"{raw}/sb/*.json"):
        for e in json.load(open(f)).get("events", []):
            v = e["competitions"][0].get("venue") or {}
            venue[e["id"]] = (v.get("address") or {}).get("state")
    hs = collections.defaultdict(collections.Counter)
    for r in rows:
        r["venue_state"] = venue.get(r["id"])
        if not r["neutral"] and r["venue_state"]:
            hs[(r["season"], r["home"])][r["venue_state"]] += 1
    last = {}; gp = collections.Counter()
    rows.sort(key=lambda r: (r["utc"], r["id"]))
    boxes = {}
    for d in box_dirs:
        for f in glob.glob(f"{d}/*.json"):
            boxes[os.path.basename(f)[:-5]] = f
    for r in rows:
        d = date.fromisoformat(r["day"])
        for side in ("home", "away"):
            t = r[side]; k = (r["season"], t)
            r[f"rest_{side}"] = min((d - last[k]).days, 10) if k in last else None
            st = hs.get((r["season"], t)); r[f"home_state_{side}"] = st.most_common(1)[0][0] if st else None
            r[f"travel_km_{side}"] = km(r[f"home_state_{side}"], r["venue_state"]) if r["venue_state"] else None
        for side in ("home", "away"):
            r[f"gp_{side}"] = gp[(r["season"], r[side])]
        for side in ("home", "away"):
            last[(r["season"], r[side])] = d
            gp[(r["season"], r[side])] += 1
        r["poss40"] = None
        p = boxes.get(r["id"])
        if p:
            try:
                b = json.load(open(p)); ts = b["teams"]
                if len(ts) == 2:
                    pp = (poss(ts[0]["stats"]) + poss(ts[1]["stats"])) / 2
                    r["poss40"] = pp * 40 / (40 + 5 * max(r["periods"] - 2, 0))
            except Exception:
                pass
    with open(out_path, "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")
    cnt = collections.Counter((r["season"], r["poss40"] is not None, r["rest_home"] is not None, r["travel_km_away"] is not None) for r in rows)
    print(sorted(cnt.items()))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3].split(","), sys.argv[4])
