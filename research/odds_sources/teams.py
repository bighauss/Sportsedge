"""Map source team names to ESPN team ids (the join key of the CBB challenger
games table).  Exact-match only on normalised name variants; anything else is
left unmapped (None) and counted, never fuzzy-guessed."""
from __future__ import annotations
import json, re, unicodedata
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent

# Hand-verified aliases (source spelling -> ESPN displayName/location).
ALIASES = {
    "CBB": {
        "uconn": "UConn Huskies", "connecticut": "UConn Huskies", "connecticut huskies": "UConn Huskies",
        "st johns": "St. John's Red Storm", "st johns red storm": "St. John's Red Storm",
        "miami fl": "Miami Hurricanes", "miami (fl)": "Miami Hurricanes", "miami oh": "Miami (OH) RedHawks",
        "ole miss": "Ole Miss Rebels", "mississippi": "Ole Miss Rebels", "usc": "USC Trojans",
        "southern california": "USC Trojans", "lsu": "LSU Tigers", "byu": "BYU Cougars", "tcu": "TCU Horned Frogs",
        "smu": "SMU Mustangs", "ucf": "UCF Knights", "vcu": "VCU Rams", "unlv": "UNLV Rebels", "utep": "UTEP Miners",
        "uab": "UAB Blazers", "pitt": "Pittsburgh Panthers", "nc state": "NC State Wolfpack",
        "north carolina st": "NC State Wolfpack", "boston u": "Boston University Terriers",
        "east tennessee st": "East Tennessee State Buccaneers", "etsu": "East Tennessee State Buccaneers",
        "east tennessee st buccaneers": "East Tennessee State Buccaneers",
        # Odds-API / TheOddsGap spellings, hand-checked against the ESPN index (2026-12-02)
        "albany great danes": "UAlbany Great Danes", "american eagles": "American University Eagles",
        "appalachian st mountaineers": "App State Mountaineers", "arkansas little rock trojans": "Little Rock Trojans",
        "army knights": "Army Black Knights", "boston univ terriers": "Boston University Terriers",
        "csu bakersfield roadrunners": "Cal State Bakersfield Roadrunners", "csu fullerton titans": "Cal State Fullerton Titans",
        "csu northridge matadors": "Cal State Northridge Matadors", "cal baptist lancers": "California Baptist Lancers",
        "central connecticut st blue devils": "Central Connecticut Blue Devils",
        "florida intl golden panthers": "Florida International Panthers", "fort wayne mastodons": "Purdue Fort Wayne Mastodons",
        "gw revolutionaries": "George Washington Revolutionaries", "george washington colonials": "George Washington Revolutionaries",
        "gardner webb bulldogs": "Gardner-Webb Runnin' Bulldogs", "grambling st tigers": "Grambling Tigers",
        "grand canyon antelopes": "Grand Canyon Lopes", "houston baptist huskies": "Houston Christian Huskies",
        "iupui jaguars": "IU Indianapolis Jaguars", "liu sharks": "Long Island University Sharks",
        "long beach st 49ers": "Long Beach State Beach", "loyola chi ramblers": "Loyola Chicago Ramblers",
        "loyola md greyhounds": "Loyola Maryland Greyhounds", "mcneese st mcneese": "McNeese Cowboys",
        "miss valley st delta devils": "Mississippi Valley State Delta Devils",
        "mt st marys mountaineers": "Mount St. Mary's Mountaineers", "n colorado bears": "Northern Colorado Bears",
        "new orleans privateers": "LSU New Orleans Privateers", "nicholls st colonels": "Nicholls Colonels",
        "prairie view panthers": "Prairie View A&M Panthers", "se missouri st redhawks": "Southeast Missouri State Redhawks",
        "sam houston st bearkats": "Sam Houston Bearkats", "seattle redhawks": "Seattle U Redhawks",
        "st thomas mn tommies": "St. Thomas Tommies", "tenn martin skyhawks": "UT Martin Skyhawks",
        "texas aandm cc islanders": "Texas A&M-Corpus Christi Islanders", "texas aandm commerce lions": "East Texas A&M Lions",
        "umkc kangaroos": "Kansas City Roos", "valparaiso crusaders": "Valparaiso Beacons",
        # deliberately unmapped: Hartford, St. Francis BKN, St. Francis (PA), LIU Brooklyn (not in current ESPN index / merged programs)
    },
    "CFB": {"appalachian st mountaineers": "App State Mountaineers", "sam houston st bearkats": "Sam Houston Bearkats",
            "southern mississippi golden eagles": "Southern Miss Golden Eagles", "umass minutemen": "Massachusetts Minutemen"},
    # franchise-level ids (relocations map to the current franchise id)
    "NFL": {"was": "Washington Commanders", "la": "Los Angeles Rams", "stl": "Los Angeles Rams",
            "oak": "Las Vegas Raiders", "sd": "Los Angeles Chargers", "jac": "Jacksonville Jaguars",
            "redskins": "Washington Commanders", "football team": "Washington Commanders",
            "washington": "Washington Commanders", "washington redskins": "Washington Commanders",
            "washington football team": "Washington Commanders", "oakland raiders": "Las Vegas Raiders",
            "san diego chargers": "Los Angeles Chargers", "st louis rams": "Los Angeles Rams",
            "ny giants": "New York Giants", "ny jets": "New York Jets", "la rams": "Los Angeles Rams",
            "la chargers": "Los Angeles Chargers"},
    "NBA": {"okc": "Oklahoma City Thunder", "bkn": "Brooklyn Nets", "gs": "Golden State Warriors",
            "sa": "San Antonio Spurs", "ny": "New York Knicks", "no": "New Orleans Pelicans",
            "utah": "Utah Jazz", "wsh": "Washington Wizards", "phx": "Phoenix Suns", "la lakers": "Los Angeles Lakers",
            "la clippers": "LA Clippers", "los angeles clippers": "LA Clippers", "hornets": "Charlotte Hornets",
            "bobcats": "Charlotte Hornets", "sonics": "Oklahoma City Thunder", "nets": "Brooklyn Nets",
            "golden state": "Golden State Warriors"},
    "NHL": {"utah hockey club": "Utah Mammoth", "utah": "Utah Mammoth", "coyotes": "Utah Mammoth",
            "arizona coyotes": "Utah Mammoth", "thrashers": "Winnipeg Jets"},
    "MLB": {"indians": "Cleveland Guardians", "athletics": "Athletics", "oakland athletics": "Athletics",
            "devil rays": "Tampa Bay Rays"},
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = s.lower().replace("&", "and")
    s = re.sub(r"[.'’()]", "", s)
    s = re.sub(r"\bstate\b", "st", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=None)
def _index(sport: str):
    teams = json.loads((HERE / "teams_espn.json").read_text())[sport]
    idx, amb = {}, set()

    def put(k, tid):
        if not k:
            return
        k = norm(k)
        if k in idx and idx[k] != tid:
            amb.add(k)
        idx[k] = tid
    for t in teams:
        put(t["displayName"], t["id"])
        put(f'{t["location"]} {t["name"]}', t["id"])
        if sport in ("CBB", "CFB"):
            put(t["location"], t["id"])          # "Oregon"
            put(t["shortDisplayName"], t["id"])
        else:
            put(t["location"], t["id"])          # "Miami" (ambiguous cities like New York/Los Angeles drop out)
            put(t["abbreviation"], t["id"])
            put(t["name"], t["id"])               # nickname "Celtics"
    byname = {norm(t["displayName"]): t["id"] for t in teams}
    for a, target in ALIASES.get(sport, {}).items():
        if norm(target) in byname:
            idx[norm(a)] = byname[norm(target)]
            amb.discard(norm(a))
    # multi-team metros: ESPN spells them differently per team (LA vs Los Angeles), so a bare city is not trusted there
    amb |= {"NBA": {"los angeles", "la"}, "NFL": {"los angeles", "la", "new york", "ny"},
            "MLB": {"los angeles", "la", "new york", "ny", "chicago"},
            "NHL": {"new york", "ny"}}.get(sport, set())
    for k in amb:
        idx.pop(k, None)                          # ambiguous => unmapped
    return idx


def team_id(sport: str, name: str | None):
    if not name:
        return None
    return _index(sport).get(norm(name))
