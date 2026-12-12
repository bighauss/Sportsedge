import json, sys, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
ST = dict(AL="Alabama",AK="Alaska",AZ="Arizona",AR="Arkansas",CA="California",CO="Colorado",CT="Connecticut",DE="Delaware",
 DC="District of Columbia",FL="Florida",GA="Georgia",HI="Hawaii",ID="Idaho",IL="Illinois",IN="Indiana",IA="Iowa",KS="Kansas",
 KY="Kentucky",LA="Louisiana",ME="Maine",MD="Maryland",MA="Massachusetts",MI="Michigan",MN="Minnesota",MS="Mississippi",
 MO="Missouri",MT="Montana",NE="Nebraska",NV="Nevada",NH="New Hampshire",NJ="New Jersey",NM="New Mexico",NY="New York",
 NC="North Carolina",ND="North Dakota",OH="Ohio",OK="Oklahoma",OR="Oregon",PA="Pennsylvania",RI="Rhode Island",
 SC="South Carolina",SD="South Dakota",TN="Tennessee",TX="Texas",UT="Utah",VT="Vermont",VA="Virginia",WA="Washington",
 WV="West Virginia",WI="Wisconsin",WY="Wyoming",PR="Puerto Rico")
d = json.load(open(sys.argv[1])); places = sorted({g["place"] for g in d["games"] if g["place"]})
out, miss = {}, []
for p in places:
    city, st = p.split("|"); want = ST.get(st)
    q = urllib.parse.urlencode({"name": city, "count": 20, "language": "en", "format": "json"})
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request("https://geocoding-api.open-meteo.com/v1/search?" + q,
            headers={"User-Agent": "sportsedge-paper-research"}), timeout=30)).get("results", [])
    except Exception as e:
        miss.append((p, "HTTP")); continue
    hit = [x for x in r if x.get("country_code") == "US" and x.get("admin1") == want] if want else []
    if not hit: miss.append((p, "NO_MATCH")); continue
    x = max(hit, key=lambda x: x.get("population") or 0)
    off = datetime(2026, 1, 15, 12, tzinfo=ZoneInfo(x["timezone"])).utcoffset().total_seconds() / 3600
    out[p] = [x["latitude"], x["longitude"], float(x.get("elevation") or 0.0), off]
    time.sleep(0.15)
json.dump(out, open(sys.argv[2], "w"), indent=0, sort_keys=True)
print(len(out), "geocoded;", len(miss), "missing:", miss[:30])
