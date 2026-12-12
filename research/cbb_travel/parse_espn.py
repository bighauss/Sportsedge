import json, glob, collections, sys
from datetime import datetime
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
games = {}
for f in sorted(glob.glob(sys.argv[1] + "/sb_*.json")):
    for e in json.load(open(f)).get("events", []):
        c = e["competitions"][0]
        if c.get("status", {}).get("type", {}).get("completed") is not True: continue
        t = {x["homeAway"]: x for x in c["competitors"]}
        if set(t) != {"home", "away"}: continue
        a = c.get("venue", {}).get("address", {})
        place = f'{a.get("city")}|{a.get("state")}' if a.get("city") and a.get("state") else None
        day = datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(ET).date().isoformat()
        games[e["id"]] = dict(gid=e["id"], date=day, home=t["home"]["team"]["id"], away=t["away"]["team"]["id"],
            home_name=t["home"]["team"].get("location"), away_name=t["away"]["team"].get("location"),
            home_short=t["home"]["team"].get("shortDisplayName"), away_short=t["away"]["team"].get("shortDisplayName"),
            hs=float(t["home"]["score"]), as_=float(t["away"]["score"]), place=place, neutral=bool(c.get("neutralSite")))
g = list(games.values())
cnt = collections.defaultdict(collections.Counter)
for x in g:
    if not x["neutral"] and x["place"]: cnt[x["home"]][x["place"]] += 1
home = {t: c.most_common(1)[0][0] for t, c in cnt.items()}
json.dump({"games": g, "home_place": home}, open(sys.argv[2], "w"))
print(len(g), "games;", len(home), "teams with home place;", len({x["place"] for x in g if x["place"]}), "places")
