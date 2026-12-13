#!/usr/bin/env python3
"""CFB RUN IT: capture -> SportsEdge CFB model -> ranked card.

Runs the existing, unmodified model in models/cfb/sportsedge_cfb_model.py on
live CFBD season data plus a user-supplied DraftKings line intake JSON.

Fail-closed rules (a game or market is WITHHELD with a reason, never estimated):
  * CFBD_API_KEY missing                  -> whole run exits 2 before any request
  * team not in CFBD advanced stats       -> game withheld
  * game already kicked off at run time   -> game withheld (stale line)
  * no live forecast for an outdoor venue -> game withheld
  * injury intake missing                 -> run exits 2 unless --allow-no-injury-feed,
                                             and then every game says "injuries: none supplied"
  * prop player not uniquely matched to CFBD season stats for that game -> prop withheld
DraftKings milestone props are one-sided (over only). Their market probability is the
raw implied probability INCLUDING vig (no fair under price exists), so blended EV is
conservative. Under bets are never generated for one-sided props.
Keys are never printed; raw captures are written only to --private-dir.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, os, re, sys, unicodedata, urllib.request, urllib.parse
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cfb_model as M  # production model, imported unchanged
import cfb_injury_intake as INJ
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import owner_price_scope as OS  # noqa: E402

# Owner scope (relayed Dec 12 2026): CFB player props are not priced; MLs only -179..+199;
# no play longer than +250. Only the prop-mechanics tests opt back in to props.
PRICE_CFB_PROPS = False
APPLY_OWNER_PRICE_SCOPE = True   # only the paper-card parity tests turn this off
NO_PROPS_REASON = "OWNER_RULE_NO_CFB_PROPS: player props are not priced"


# Main-quote admission, same rules as CBB main_quote_sanity (models/cbb/cbb_run_it.py): an intake
# price that is not valid American odds, or a pair with an impossible no-vig sum, is withheld with
# a named reason before the frozen pricer sees it (a 0 used to crash the whole run, -50 was priced).
MAX_ABS_PRICE = 5000
OVERROUND_RANGE = (-0.005, 0.25)
QUOTE_PAIRS = (("ML", "homeMoneyline", "awayMoneyline"), ("Spread", "spreadHomeOdds", "spreadAwayOdds"),
               ("Total", "overOdds", "underOdds"), ("{H} TT", "homeTTOver", "homeTTUnder"),
               ("{A} TT", "awayTTOver", "awayTTUnder"), ("1H Total", "h1Over", "h1Under"),
               ("1H Spread", "h1HomeOdds", "h1AwayOdds"))


def _american(v):
    if isinstance(v, bool) or v is None:
        raise ValueError
    if isinstance(v, float):
        if v != int(v):
            raise ValueError
        v = int(v)
    a = int(str(v).strip())
    if abs(a) < 100:
        raise ValueError
    return a


def quote_sanity(pa, pb):
    """Reason code if this two-sided quote must not be priced, else None. Never looks at the model."""
    try:
        a, b = _american(pa), _american(pb)
    except (TypeError, ValueError):
        return "INVALID_PRICE: quote price not valid American odds"
    if abs(a) > MAX_ABS_PRICE or abs(b) > MAX_ABS_PRICE:
        return "IMPLAUSIBLE_PRICE_MAGNITUDE: implausible quote price magnitude"
    over = M.imp(a) + M.imp(b) - 1
    if not OVERROUND_RANGE[0] <= over <= OVERROUND_RANGE[1]:
        return f"NOVIG_SUM_OUT_OF_RANGE: quote overround {over:.3f}"
    return None


def admit_quotes(line, label):
    """Copy of line with refused quotes blanked (the pricer skips them), plus named withholds."""
    out, refused = dict(line), []
    for market, ka, kb in QUOTE_PAIRS:
        if line.get(ka) is None or line.get(kb) is None:
            continue
        why = quote_sanity(line[ka], line[kb])
        if why:
            out[ka] = out[kb] = None
            refused.append((label, f"{market.format(H=line['homeTeam'], A=line['awayTeam'])}: {why}"))
    return out, refused


# Owner rulings Dec 12 2026 (#687). Lane caps: at most 3 ranked plays per game and one position per
# (game, cluster); the cluster is the frozen model's own correlation signal. Bowl Overs: every Over
# lean in a postseason game is BIAS_SUSPECT_431 (#431 totals bias; model +7.75 pts vs DK on the
# Dec 12 bowl slate) and is not shipped as a ranked edge until a preregistered fix earns its way in.
MAX_PLAYS_PER_GAME = 3
BIAS_431_REASON = ("BIAS_SUSPECT_431: bowl Over lean; the model's totals run high vs DK (#431), "
                   "so this is not an edge")


def bowl_over_bias(card, bowl_ids):
    kept, refused = [], []
    for r in card:
        if r.get("gameId") in bowl_ids and r.get("direction") == "over":
            refused.append((r["game"], f"{r['market']} {r['pick']}: {BIAS_431_REASON}"))
        else:
            kept.append(r)
    return kept, refused


def lane_caps(card):
    """card is ranked best-first. Re-ranks the kept rows; refused rows carry a named reason."""
    kept, refused, seen, per_game = [], [], set(), {}
    for r in card:
        cluster = (r.get("gameId"), r.get("signal"))
        if cluster in seen:
            refused.append((r["game"], f"{r['market']} {r['pick']}: STACK_CAP_CLUSTER: same game and cluster "
                                       "as a higher-ranked play")); continue
        if per_game.get(r.get("gameId"), 0) >= MAX_PLAYS_PER_GAME:
            refused.append((r["game"], f"{r['market']} {r['pick']}: STACK_CAP_GAME: game already has "
                                       f"{MAX_PLAYS_PER_GAME} ranked plays")); continue
        seen.add(cluster); per_game[r.get("gameId")] = per_game.get(r.get("gameId"), 0) + 1
        kept.append(r)
    for i, r in enumerate(kept, 1):
        r["rank"] = i; r["stack_flag"] = ""      # one position per cluster: no stacks remain
    return kept, refused


def apply_owner_price_scope(rows):
    """Refuse whole two-sided quotes (grouped by game and market) that break the owner scope."""
    groups = {}
    for r in rows:
        groups.setdefault((r.get("gameId"), r.get("market")), []).append(r)
    kept, refused = [], []
    for (_, market), rs in groups.items():
        why = OS.refusal([r.get("odds") for r in rs], moneyline=market in ("ML", "1H ML"))
        if why:
            refused.append((rs[0].get("game"), f"{market}: {why}"))
        else:
            kept += rs
    return kept, refused

CT = ZoneInfo("America/Chicago")
# Frozen model file must match the reviewed research engine.
MODEL_SHA256_PIN = "1f24cf1a925147a1601d0ba2f04ada30c4cf25173ab6df73bcb16016cff735be"
CFBD = "https://api.collegefootballdata.com"
ALIASES = {"miamifl": ["miami"], "ulm": ["ulmonroe", "louisianamonroe"],
           "fiu": ["floridainternational"], "uconn": ["connecticut"]}

def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())

class Fail(Exception):
    pass


def require_cfbd_neutral_flag(game):
    """Fail closed before the unchanged frozen model can coerce unknown -> home.

    This protects the CFB RUN IT entrypoint; it does not rewrite or certify the
    separately SHA-pinned legacy model's direct-call behavior.
    """
    if type(game.get("neutralSite")) is not bool:
        raise Fail("CFBD neutralSite missing or not boolean")
    return game["neutralSite"]

# ---------------------------------------------------------------- fetch
def http_bytes(url, key=None, timeout=60):
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               **({"Authorization": f"Bearer {key}"} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise Fail(f"HTTP_{r.status}")
        body = r.read()
    if key and key.encode() in body:
        raise Fail("SECRET_ECHO")
    return body

def http_json(url, key=None, timeout=60):
    return json.loads(http_bytes(url, key, timeout))

def sha256(b):
    return hashlib.sha256(b).hexdigest()

# Season-wide CFBD aggregates can take well over 60 s to build server-side (live #583 run
# 46183758048: /stats/season/advanced TimeoutError with 786 calls of quota left). Slow
# endpoints get a longer read timeout, and every endpoint gets ONE bounded retry on a
# timeout or 5xx/429 only. Auth and other 4xx errors are never retried.
SLOW_ENDPOINTS = {"advanced", "team_stats", "player_rushing", "player_passing", "player_receiving"}
SLOW_TIMEOUT, DEFAULT_TIMEOUT, RETRY_SLEEP = 240, 60, 5


def _retryable(e):
    code = getattr(e, "code", None)
    if type(code) is int:
        return code == 429 or 500 <= code <= 599
    return isinstance(e, (TimeoutError, OSError)) and not isinstance(e, Fail)


def _fetch_patient(fetch, url, key, name, sleep=None):
    timeout = SLOW_TIMEOUT if name in SLOW_ENDPOINTS else DEFAULT_TIMEOUT
    call = (lambda: fetch(url, key)) if fetch is not http_bytes else (lambda: fetch(url, key, timeout))
    try:
        return call()
    except Exception as e:
        if not _retryable(e):
            raise
        (sleep or __import__("time").sleep)(RETRY_SLEEP)
        return call()


# CFBD conference abbreviations covering every FBS team (incl. independents).
FBS_CONFERENCES = ("ACC", "B12", "B1G", "SEC", "PAC", "AAC", "CUSA", "MAC", "MWC", "SBC", "Ind")


def _advanced_by_conference(fetch, q, season, key, raw, receipts):
    merged, seen = [], {}
    for conf in FBS_CONFERENCES:
        url = q("/stats/season/advanced", year=season, excludeGarbageTime="true", conference=conf)
        try:
            b = _fetch_patient(fetch, url, key, "advanced")
            rows = json.loads(b)
        except Exception as e:  # numeric status only
            code = getattr(e, "code", None)
            status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
            raise Fail(f"CFBD_advanced_BLOCKED:{type(e).__name__}{status}")
        if not isinstance(rows, list):
            raise Fail("CFBD_advanced_BLOCKED:ValueError")
        src = f"advanced__{conf}"
        raw[src] = b
        receipts.append({"source": src, "provider": "collegefootballdata.com", "bytes": len(b),
                         "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
        for r in rows:
            t = r.get("team") if isinstance(r, dict) else None
            if not isinstance(t, str):
                raise Fail("CFBD_advanced_BLOCKED:ValueError")
            if t in seen:
                if seen[t] != r:
                    raise Fail("CFBD_advanced_BLOCKED:ValueError")   # conflicting duplicate team
                continue
            seen[t] = r
            merged.append(r)
    if not merged:
        raise Fail("CFBD_advanced_BLOCKED:ValueError")
    return merged


def merge_postseason(regular, post):
    """Regular + postseason game lists for a bowl-season run.

    CFBD numbers postseason games week 1, and the frozen model fades its preseason talent/returning
    prior by week (gone by week 6), so a bowl passed through as week 1 would reapply most of that prior.
    Each postseason game is passed on as week = last regular week + 1 (prior fully faded); CFBD's own
    week is kept as cfbd_week. A postseason id that is also a regular-season id fails closed.
    """
    if not isinstance(post, list) or any(not isinstance(g, dict) for g in post):
        raise Fail("CFBD_games_postseason_BLOCKED:ValueError")
    last = max((int(g.get("week") or 0) for g in regular), default=0)
    ids = {g.get("id") for g in regular}
    out = list(regular)
    for g in post:
        if g.get("id") in ids:
            raise Fail("CFBD_POSTSEASON_ID_COLLIDES_WITH_REGULAR")
        out.append(dict(g, cfbd_week=g.get("week"), week=last + 1))
    return out


def capture_cfbd(season, key, fetch=http_bytes, include_postseason=False):
    """Returns (parsed capture, raw bytes by source, receipts). Raw bytes are kept for the
    private archive; receipts (sha256, bytes, observed time) are public."""
    # include_postseason (opt-in, bowl season): also fetch seasonType=postseason games; the default
    # regular-season request is unchanged. Merged by merge_postseason().
    q = lambda p, **kw: f"{CFBD}{p}?" + urllib.parse.urlencode(kw)
    eps = {
        "games": q("/games", year=season, seasonType="regular", classification="fbs"),
        **({"games_postseason": q("/games", year=season, seasonType="postseason", classification="fbs")}
           if include_postseason else {}),
        "advanced": q("/stats/season/advanced", year=season, excludeGarbageTime="true"),
        "team_stats": q("/stats/season", year=season),
        "talent": q("/talent", year=season),
        "returning": q("/player/returning", year=season),
        "ratings": q("/ratings/sp", year=season),
        "teams": q("/teams/fbs", year=season),
        "venues": q("/venues"),
        "player_rushing": q("/stats/player/season", year=season, category="rushing"),
        "player_passing": q("/stats/player/season", year=season, category="passing"),
        "player_receiving": q("/stats/player/season", year=season, category="receiving"),
    }
    out, raw, receipts = {}, {}, []
    for name, url in eps.items():
        if name == "advanced":
            try:
                b = _fetch_patient(fetch, url, key, name)
                out[name] = json.loads(b)
            except Exception as e:
                if not _retryable(e):
                    code = getattr(e, "code", None)
                    status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
                    raise Fail(f"CFBD_{name}_BLOCKED:{type(e).__name__}{status}")
                # Live #583 run 46186400685: the one-shot season aggregate 504s server-side.
                # Same endpoint, same parameters, split by FBS conference; every part must
                # succeed and every team must appear once, else fail closed (no partial league).
                out[name] = _advanced_by_conference(fetch, q, season, key, raw, receipts)
                continue
            raw[name] = b
            receipts.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                             "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            continue
        try:
            b = _fetch_patient(fetch, url, key, name)
            out[name] = json.loads(b)
        except Exception as e:  # never echo the key; url has no key
            # Numeric HTTP status only (e.g. 401/403/429/5xx), never the body or headers.
            code = getattr(e, "code", None)
            status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
            raise Fail(f"CFBD_{name}_BLOCKED:{type(e).__name__}{status}")
        raw[name] = b
        receipts.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                         "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    if include_postseason:
        out["games"] = merge_postseason(out["games"], out.pop("games_postseason"))
    if "advanced__ACC" in raw:
        # Split capture must cover the whole FBS league CFBD itself lists, or league means
        # would silently come from a partial league (e.g. an unrecognized conference code).
        fbs = {t.get("school") for t in out.get("teams", []) if isinstance(t, dict)}
        have = {r["team"] for r in out["advanced"]}
        if not fbs or not fbs <= have:
            raise Fail("CFBD_advanced_BLOCKED:ValueError")
    return out, raw, receipts

# Open-meteo's maximum range. Long-lead forecasts are weak, so each priced game's card note
# states the forecast lead time; a rerun nearer kickoff replaces it.
WEATHER_FORECAST_DAYS = 16
# Requests were sent back to back and open-meteo answered 429 / connection reset (Dec 12 bowl
# run: 27 of 37 games withheld). Space them, and retry ONCE on 429/5xx/timeout/reset only.
WEATHER_MIN_GAP_S, WEATHER_RETRY_SLEEP_S = 1.5, 10
_weather_last = [None]


def weather_url(lat, lon):
    return "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "hourly": "wind_speed_10m,precipitation,snowfall",
        "wind_speed_unit": "mph", "timezone": "UTC", "forecast_days": WEATHER_FORECAST_DAYS})


def weather_bytes(url, fetch=None, sleep=None, clock=None):
    """Paced weather GET. A second failure raises, and the caller withholds the game."""
    import time
    fetch, sleep, clock = fetch or http_bytes, sleep or time.sleep, clock or time.monotonic

    def call():
        if _weather_last[0] is not None:
            wait = WEATHER_MIN_GAP_S - (clock() - _weather_last[0])
            if wait > 0:
                sleep(wait)
        try:
            return fetch(url)
        finally:
            _weather_last[0] = clock()
    try:
        return call()
    except Exception as e:
        if not _retryable(e):
            raise
        sleep(WEATHER_RETRY_SLEEP_S)
        return call()

def weather_values(d, kickoff_utc):
    """Translate only captured forecast fields; original response bytes are archived by main."""
    hrs = d["hourly"]["time"]; tgt = kickoff_utc.strftime("%Y-%m-%dT%H:00")
    if tgt not in hrs:
        raise Fail("FORECAST_HOUR_MISSING")
    i = hrs.index(tgt)
    rows = [min(i + k, len(hrs) - 1) for k in range(4)]  # ~game window
    wind = max(d["hourly"]["wind_speed_10m"][j] for j in rows)
    rain = sum(d["hourly"]["precipitation"][j] for j in rows)
    snow = sum(d["hourly"]["snowfall"][j] for j in rows)
    ptype = "snow" if snow >= 0.5 else "heavy_rain" if rain >= 6 else "light" if rain >= 0.5 else "none"
    return {"windSpeed": round(wind, 1), "precipitation_type": ptype, "isForecast": True}

# NWS fallback (api.weather.gov: public, no key, US venues). open-meteo's free quota is per IP and
# shared cloud egress IPs exhaust it. The gridpoint series is read into the SAME fields, window and
# thresholds as weather_values: wind = max at the 4 kickoff-window hours; precipitation/snowfall =
# the 4 hours ending at kickoff+3h (open-meteo hourly sums cover the preceding hour), prorated from
# NWS multi-hour blocks. Any window hour not covered by a series fails closed.
NWS_HOST = "https://api.weather.gov/"
NWS_UA = "sportsedge-paper-research (github.com/bighauss/Sportsedge)"
KMH_PER_MPH = 1.609344


def nws_points_url(lat, lon):
    return f"{NWS_HOST}points/{float(lat):.4f},{float(lon):.4f}"


def nws_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"Accept": "application/geo+json", "User-Agent": NWS_UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise Fail(f"HTTP_{r.status}")
        return r.read()


def _iso_dur_h(d):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?", d)
    if not m or d in ("P", "PT"):
        raise Fail("NWS_DURATION_UNPARSABLE:" + d)
    return int(m.group(1) or 0) * 24 + int(m.group(2) or 0)


def _nws_series(props, key, uom):
    s = props.get(key) or {}
    if s.get("uom") != uom:
        raise Fail(f"NWS_UNIT_UNEXPECTED:{key}:{s.get('uom')}")
    out = []
    for v in s.get("values", []):
        start, dur = v["validTime"].split("/")
        t0 = dt.datetime.fromisoformat(start).astimezone(dt.timezone.utc)
        h = _iso_dur_h(dur)
        if v.get("value") is None or h <= 0:
            continue
        out.append((t0, t0 + dt.timedelta(hours=h), float(v["value"])))
    return out


def nws_values(d, kickoff_utc):
    """NWS gridpoint JSON -> {windSpeed, precipitation_type, isForecast}, as weather_values."""
    p = d["properties"]
    k0 = kickoff_utc.astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    H = dt.timedelta(hours=1)
    wind = _nws_series(p, "windSpeed", "wmoUnit:km_h-1")
    winds = []
    for k in range(4):
        t = k0 + k * H
        hit = [v for a, b, v in wind if a <= t < b]
        if not hit:
            raise Fail("FORECAST_HOUR_MISSING")
        winds.append(hit[0] / KMH_PER_MPH)
    lo, hi = k0 - H, k0 + 3 * H

    def window_sum(key):
        series, covered, total = _nws_series(p, key, "wmoUnit:mm"), dt.timedelta(0), 0.0
        for a, b, v in series:
            ov = min(b, hi) - max(a, lo)
            if ov > dt.timedelta(0):
                covered += ov; total += v * (ov / (b - a))
        if covered < hi - lo:
            raise Fail("FORECAST_HOUR_MISSING")
        return total
    rain, snow_cm = window_sum("quantitativePrecipitation"), window_sum("snowfallAmount") / 10
    ptype = "snow" if snow_cm >= 0.5 else "heavy_rain" if rain >= 6 else "light" if rain >= 0.5 else "none"
    return {"windSpeed": round(max(winds), 1), "precipitation_type": ptype, "isForecast": True}


def live_weather(lat, lon, kickoff_utc, game_id, raw, receipts, om_get=None, nws_get=None):
    """open-meteo first, NWS on failure. Original bytes and sha256 receipts are kept for every
    response used; returns the weather fields plus "source". Raises Fail -> the game is withheld."""
    om_get, nws_get = om_get or weather_bytes, nws_get or (lambda u: weather_bytes(u, fetch=nws_bytes))
    source = f"weather_game_{game_id}"
    if source in raw or source + "_nws_grid" in raw:
        raise Fail("DUPLICATE_WEATHER_GAME_ID")

    def keep(name, provider, body):
        raw[name] = body
        receipts.append({"source": name, "provider": provider, "game_id": game_id, "bytes": len(body),
                         "sha256": sha256(body), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    try:
        body = om_get(weather_url(lat, lon))
        keep(source, "open-meteo.com", body)       # stored before parsing: a bad source still has a receipt
        return {**weather_values(json.loads(body), kickoff_utc), "source": "open-meteo.com"}
    except Exception as om_err:
        om_why = f"{type(om_err).__name__}: {om_err}"
    try:
        pts = nws_get(nws_points_url(lat, lon)); keep(source + "_nws_points", "api.weather.gov", pts)
        url = json.loads(pts)["properties"]["forecastGridData"]
        if not (isinstance(url, str) and url.startswith(NWS_HOST + "gridpoints/")):
            raise Fail("NWS_GRID_URL_UNEXPECTED")
        grid_b = nws_get(url); keep(source + "_nws_grid", "api.weather.gov", grid_b)
        return {**nws_values(json.loads(grid_b), kickoff_utc), "source": "api.weather.gov"}
    except Fail as e:
        raise Fail(f"{e} (open-meteo: {om_why})") from None
    except Exception as e:
        raise Fail(f"NWS {type(e).__name__}: {e} (open-meteo: {om_why})") from None


def fetch_weather(lat, lon, kickoff_utc, game_id=None, fetch=http_json):
    """Standalone weather helper; live runner wraps this with original-byte receipts."""
    return weather_values(fetch(weather_url(lat, lon)), kickoff_utc)

# ---------------------------------------------------------------- model input shaping (no estimates)
REQUIRED_ADV = ["offense.plays", "offense.drives", "offense.ppa", "offense.successRate",
                "offense.explosiveness", "offense.pointsPerOpportunity", "offense.fieldPosition.averageStart",
                "offense.rushingPlays.ppa", "offense.passingPlays.ppa", "offense.passingPlays.rate",
                "defense.ppa", "defense.successRate", "defense.explosiveness",
                "defense.pointsPerOpportunity", "defense.havoc.total",
                "defense.rushingPlays.ppa", "defense.passingPlays.ppa"]

def missing_adv(row):
    return [k for k in REQUIRED_ADV if M.g(row, k) is None]

def games_played(games, now_utc):
    """Count only unique, previously completed game IDs observed in the live snapshot.

    A missing or duplicate event ID makes every involved team's denominator
    unknown; the caller withholds that team rather than silently undercounting
    or inflating its per-game production.
    """
    seen, ambiguous = {}, set()
    for g in games:
        sides = {g.get("homeTeam"), g.get("awayTeam")}
        game_id = g.get("id")
        if game_id in (None, "", 0):
            ambiguous.update(sides)
            continue
        key = str(game_id)
        if key in seen:
            ambiguous.update(sides)
            ambiguous.update((seen[key].get("homeTeam"), seen[key].get("awayTeam")))
            continue
        seen[key] = g
    n = {}
    for g in seen.values():
        ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        if g.get("completed") and ko < now_utc:
            for t in (g["homeTeam"], g["awayTeam"]):
                n[t] = n.get(t, 0) + 1
    for t in ambiguous:
        n.pop(t, None)
    return n

def with_games(adv, gp):
    """Copies of advanced rows with an explicit `games` count; rows lacking a count are left
    without one and flagged by the caller (no estimate is inserted)."""
    out = []
    for r in adv:
        r2 = dict(r)
        if gp.get(r["team"]):
            r2["games"] = gp[r["team"]]
        out.append(r2)
    return out

def sp_relative(ratings):
    """CFBD SP+ offense/defense are absolute; the model expects points vs average team."""
    ro = [g for g in ratings if g.get("team") and g.get("team") != "nationalAverages"
          and M.g(g, "offense.rating") is not None and M.g(g, "defense.rating") is not None]
    if not ro:
        return {}
    mo = sum(M.g(r, "offense.rating") for r in ro) / len(ro)
    md = sum(M.g(r, "defense.rating") for r in ro) / len(ro)
    return {r["team"]: {"team": r["team"], "rating": r.get("rating"),
                        "offense": {"rating": M.g(r, "offense.rating") - mo},
                        "defense": {"rating": M.g(r, "defense.rating") - md}} for r in ro}

def team_volume(team_stats):
    v = {}
    for r in team_stats:
        v.setdefault(r["team"], {})[r.get("statName")] = float(r.get("statValue") or 0)
    return v

def player_table(cap):
    """Keyed by (team, CFBD playerId). Rows without a provider ID are dropped (never name-keyed).
    A playerId seen on two teams or under two names is quarantined."""
    p, names, teams = {}, {}, {}
    for cat in ("rushing", "passing", "receiving"):
        for r in cap["player_" + cat]:
            pid = r.get("playerId")
            if pid in (None, "", 0):
                continue
            pid = str(pid)
            names.setdefault(pid, set()).add(r["player"]); teams.setdefault(pid, set()).add(r["team"])
            p.setdefault((r["team"], pid), {"name": r["player"]})[f"{cat}.{r['statType']}"] = float(r["stat"] or 0)
    bad = {pid for pid in names if len(names[pid]) > 1 or len(teams[pid]) > 1}
    return {k: v for k, v in p.items() if k[1] not in bad}

def usage_row(player, team, market, stats, vol):
    tv = vol.get(team, {})
    ra, pa = tv.get("rushingAttempts"), tv.get("passAttempts")
    s = stats
    if market == "rush_yds":
        car = s.get("rushing.CAR")
        if not car or not ra: return None
        return {"share": car / ra, "eff": s.get("rushing.YDS", 0) / car}
    if market == "pass_yds":
        att = s.get("passing.ATT")
        if not att or not pa: return None
        return {"share": att / pa, "eff": s.get("passing.YDS", 0) / att}
    if market in ("rec_yds", "receptions"):
        rec = s.get("receiving.REC")
        if not rec or not pa: return None
        return {"share": rec / pa, "eff": (s.get("receiving.YDS", 0) / rec) if market == "rec_yds" else 1.0}
    return None

def match_player(name, teams, ptable, truncated=False):
    """Exact normalized name within the game's two teams -> exactly one provider ID.
    Prefix match only for names DraftKings truncated with an ellipsis. Otherwise None."""
    n = norm(name)
    hits = [k for k, v in ptable.items() if k[0] in teams and
            (norm(v["name"]) == n or (truncated and norm(v["name"]).startswith(n)))]
    return hits[0] if len(hits) == 1 else None

# ---------------------------------------------------------------- run
def run(intake, cap, now_utc, weather_fetch=fetch_weather, allow_no_injury_feed=False, legacy_inputs=False,
        injury_file=None):
    if sha256(open(M.__file__, "rb").read()) != MODEL_SHA256_PIN:
        raise Fail("FROZEN_MODEL_FILE_SHA_DRIFT")
    adv = cap["advanced"] if legacy_inputs else with_games(cap["advanced"], games_played(cap["games"], now_utc))
    teamkey = {norm(r["team"]): r["team"] for r in adv}
    def resolve(name):
        n = norm(name.replace("…", ""))
        for c in [n] + ALIASES.get(n, []):
            if c in teamkey: return teamkey[c]
        c = [v for k, v in teamkey.items() if k.startswith(n)] if name.endswith("…") else []
        return c[0] if len(c) == 1 else None
    if injury_file is not None:   # (doc, path): manual phone file overrides inline intake rows
        merged = INJ.merge(intake.copy(), injury_file[0], injury_file[1], resolve)
        intake.clear(); intake.update(merged)
    if "injuries" not in intake and not allow_no_injury_feed:
        raise Fail("INJURY_INTAKE_MISSING")
    inj = intake.get("injuries", [])
    venues = {v.get("id"): v for v in cap["venues"]}
    ctx = {"adv": M.by(adv, "team"), "lm": M.league_means(adv),
           "talent": M.by(cap["talent"], "team"), "ret": M.by(cap["returning"], "team"),
           "ratings": sp_relative(cap["ratings"]), "teams": M.by(cap["teams"], "school"),
           "venues": {}, "injuries": inj, "weather": {}, "rest": {}, "cross": {}, "usage": []}
    games_by_pair = {}
    for g in cap["games"]:
        if g.get("completed"): continue
        k = (g["awayTeam"], g["homeTeam"])
        games_by_pair[k] = None if k in games_by_pair else g     # duplicate pair -> unusable
    games_by_pair = {k: v for k, v in games_by_pair.items() if v is not None}
    ptable, vol = player_table(cap), team_volume(cap["team_stats"])
    rows, projs, withheld, meta, bowl_ids = [], [], [], {}, set()
    # a game listed twice in the intake (same or conflicting quotes) is withheld whole, never priced twice
    pair = lambda L: (resolve(L["awayTeam"]) or L["awayTeam"], resolve(L["homeTeam"]) or L["homeTeam"])
    n_lines = {}
    for L in intake["lines"]:
        n_lines[pair(L)] = n_lines.get(pair(L), 0) + 1
    for L in intake["lines"]:
        label = f"{L['awayTeam']} @ {L['homeTeam']}"
        if n_lines[pair(L)] > 1:
            withheld.append((label, f"DUPLICATE_INTAKE_GAME: {n_lines[pair(L)]} intake lines for one game")); continue
        A, H = resolve(L["awayTeam"]), resolve(L["homeTeam"])
        if not A or not H:
            withheld.append((label, "team not in CFBD FBS advanced stats (FCS or unmatched name)")); continue
        if not legacy_inputs:
            bad = [f"{t}: {', '.join(missing_adv(ctx['adv'][t]))}" for t in (A, H) if missing_adv(ctx["adv"][t])]
            bad += [f"{t}: games played unknown" for t in (A, H) if not ctx["adv"][t].get("games")]
            if bad:
                withheld.append((label, "required input missing -> " + "; ".join(bad))); continue
        g = games_by_pair.get((A, H))
        if not g:
            why = "home/away orientation mismatch with CFBD" if games_by_pair.get((H, A)) else "no CFBD game record"
            withheld.append((label, why)); continue
        if L.get("cfbd_game_id") is not None and str(L["cfbd_game_id"]) != str(g["id"]):
            withheld.append((label, f"intake game id {L['cfbd_game_id']} != CFBD {g['id']}")); continue
        if g.get("seasonType") == "postseason":
            bowl_ids.add(g["id"])
        ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        if L.get("kickoff_ct"):
            want = dt.datetime.combine(ko.astimezone(CT).date(),
                                       dt.datetime.strptime(L["kickoff_ct"], "%I:%M %p").time(), CT)
            if abs((ko - want).total_seconds()) > 20 * 60:
                withheld.append((label, f"kickoff mismatch: DK {L['kickoff_ct']} CT vs CFBD {ko.astimezone(CT):%-I:%M %p} CT")); continue
        if g.get("completed") or ko <= now_utc:
            withheld.append((label, f"kicked off {ko.astimezone(CT):%-I:%M %p} CT before run")); continue
        # Unknown venue status is not an eligible home game; quarantine before
        # weather/adjustments/projection rather than bool(None) -> False.
        try:
            require_cfbd_neutral_flag(g)
        except Fail as exc:
            withheld.append((label, str(exc))); continue
        ven = venues.get(g.get("venueId"), {})
        dome = bool(ven.get("dome"))
        if not dome:
            lat = next((v for v in (ven.get("latitude"), M.g(ven, "location.x"), M.g(ven, "location.latitude")) if v is not None), None)
            lon = next((v for v in (ven.get("longitude"), M.g(ven, "location.y"), M.g(ven, "location.longitude")) if v is not None), None)
            if lat is None:
                withheld.append((label, "venue coordinates missing -> no forecast")); continue
            try:
                w = weather_fetch(lat, lon, ko.astimezone(dt.timezone.utc), g["id"])
            except Exception as e:
                withheld.append((label, f"weather forecast unavailable ({e})")); continue
            w = dict(w); weather_source = w.pop("source", None)
            ctx["weather"][g["id"]] = {**w, "gameId": g["id"], "roof": "open"}
            weather_lead_d = (ko - now_utc).total_seconds() / 86400
        line = dict(L, homeTeam=H, awayTeam=A)
        try:
            pj = M.run_game(g, ctx)
        except Exception as e:
            withheld.append((label, f"model error: {e}")); continue
        if not dome:   # kept out of notes: notes must equal the frozen model's (parity test)
            pj["weather_lead_d"] = round(weather_lead_d, 1)
            if weather_source:
                pj["weather_source"] = weather_source
        if "injuries" not in intake:
            pj["notes"].append("injuries: none supplied")
        else:
            gap = INJ.missing_coverage(intake, (A, H))
            if gap: pj["notes"].append("injury coverage missing: " + ", ".join(gap))
            for r in intake.get("injuries_listed", []):
                if r["team"] in (A, H):
                    pj["notes"].append(f"injury {r['team']} {r['player']} {r['status']} "
                                       f"{'applied ' + r['role'] if r['applied'] else 'listed only'} [{r['source']}]")
        pj["kickoff_ct"] = f"{ko.astimezone(CT):%-I:%M %p} CT"; pj["kickoff_utc"] = ko.isoformat()
        projs.append(pj)
        if any(OS.excluded(t) for t in (L["awayTeam"], L["homeTeam"], A, H)):
            # owner rule is "not priced": the game is projected but no row is priced
            withheld.append((label, OS.EXCLUSION_REASON)); continue
        line, bad_quotes = admit_quotes(line, label)
        withheld += bad_quotes
        game_rows, scope_refused = (apply_owner_price_scope(M.price_game(pj, line)) if APPLY_OWNER_PRICE_SCOPE
                                    else (M.price_game(pj, line), []))
        rows += game_rows; withheld += scope_refused
        for mk, need in (("homeTT", f"{H} team total"), ("awayTT", f"{A} team total")):
            if line.get(mk) is None: withheld.append((label, f"{need}: no line in intake"))
        # one-sided milestone props
        for p in intake.get("props", []):
            if resolve(p["away"]) != A or resolve(p["home"]) != H: continue
            if not PRICE_CFB_PROPS:
                withheld.append((label, f"{NO_PROPS_REASON}: {p['player']} {p['market']}")); continue
            hit = match_player(p["player"], (A, H), ptable, p.get("truncated", False))
            if not hit:
                withheld.append((label, f"prop {p['player']} {p['market']}: player identity not unique in CFBD")); continue
            team, pid = hit; player = ptable[hit]["name"]
            u = usage_row(player, team, p["market"], ptable[hit], vol)
            if not u:
                withheld.append((label, f"prop {player} {p['market']}: no season usage")); continue
            mm, why = M.project_prop({"team": team, "market": p["market"], **u}, pj, ctx)
            sd_f = M.PROP_SD_FRAC.get(p["market"], 0.45)
            p_imp = M.imp(p["overOdds"])
            sd_line = max(1.0, sd_f * float(p["line"]))
            mkt_mean = float(p["line"]) + sd_line * M.N.inv_cdf(min(max(p_imp, 1e-4), 1 - 1e-4))
            # P0 independent projections (#57): the forecast mean is the model's own projection.
            # The DK-implied mean is kept only as a comparison diagnostic, never as an input.
            mean = mm
            po = M.pgt(mean, float(p["line"]), max(1.0, sd_f * mean))
            M.bet(rows, pj, f"Prop {p['market']}", f"{player} Over {p['line']}", p["line"], p["overOdds"],
                  po, p_imp, "over", f"{g['id']}|PTS|UP|{player}", mean)
            rows[-1]["player_id"] = pid
            rows[-1]["why"] = f"{team}: {why}; model {mm:.1f} (market-blind mean) / mkt-implied {mkt_mean:.1f} diagnostic only (one-sided, vig in mkt p)"
    card, bias_refused = bowl_over_bias(M.finalize(rows), bowl_ids)
    card, capped = lane_caps(card)
    withheld += bias_refused + capped
    return card, projs, withheld, ctx

INJURY_MAX_AGE_H = 6

def eligibility(intake, now_utc, teams=()):
    """Card-level eligibility. This runner never emits official wagers: the model is unvalidated.
    Reasons are listed so a missing input is never mistaken for a model finding."""
    reasons = ["MODEL_UNVALIDATED_PAPER_0U"]
    if "injuries" not in intake:
        reasons.append("INJURY_INTAKE_MISSING")
    else:
        rv = intake.get("injuries_reviewed_utc")
        if not rv:
            reasons.append("INJURY_REVIEW_TIME_MISSING")
        else:
            try:
                reviewed = dt.datetime.fromisoformat(rv.replace("Z", "+00:00"))
                delta = (now_utc - reviewed).total_seconds()
            except (ValueError, TypeError):
                reasons.append("INJURY_REVIEW_TIME_INVALID")
            else:
                if delta < 0:
                    reasons.append("INJURY_REVIEW_FUTURE")
                elif delta > INJURY_MAX_AGE_H * 3600:
                    reasons.append("INJURY_REVIEW_STALE")
        gap = INJ.missing_coverage(intake, teams)
        if gap: reasons.append("INJURY_COVERAGE_PARTIAL: " + ", ".join(gap))
    return {"state": "RESEARCH_ONLY", "official_counted": 0, "approved_stake_u": 0, "reasons": reasons}

def to_doc(card, projs, withheld, intake, now_utc, receipts):
    """Two separate records: raw model projections and the market-adjusted card."""
    raw = [{"game": f"{p['away']} @ {p['home']}", "cfbd_game_id": p["game"]["id"], "kickoff_utc": p["kickoff_utc"],
            "kickoff_ct": p["kickoff_ct"], "pts_home": p["pts_home"], "pts_away": p["pts_away"],
            "margin": p["margin"], "total": p["total"], "plays": p["plays"], "ratings_pts": p["ratings_pts"],
            "matchup_pts": p["matchup_pts"], "hfa": p["hfa"], "weather": p["weather"],
            "weather_lead_d": p.get("weather_lead_d"), "weather_source": p.get("weather_source"),
            "notes": p["notes"]}
           for p in projs]
    ko = {r["game"]: r["kickoff_utc"] for r in raw}
    rows = []
    import cfb_push_challenger as CH
    for r in card:
        r = {k: v for k, v in r.items() if k not in ("p_blend", "ev_blend")} | {
            "p_blend": r["p_blend"], "ev_blend": r["ev_blend"], "kickoff_utc": ko.get(r["game"])}
        # Nov 29 2026: show the push-aware / market-anchored challenger beside the frozen row.
        # Frozen p/EV/rank/stars are untouched.
        c = CH.reprice(r)
        r.update({k: c[k] for k in c if k.startswith("challenger_")})
        rows.append(r)
    return {"model_projections": {"schema": "sportsedge-cfb-run-it-raw-v1",
                                  "model_file_sha256": sha256(open(M.__file__, "rb").read()),
                                  "run_utc": now_utc.isoformat(), "games": raw},
            "card": {"schema": "sportsedge-cfb-run-it-card-v1", "run_utc": now_utc.isoformat(),
                     "lines_captured": intake.get("captured"), "eligibility": eligibility(intake, now_utc, [t for p in projs for t in (p["away"], p["home"])]),
                     "receipts": receipts, "rows": rows, "withheld": [list(w) for w in withheld]}}

def recheck(doc, now_utc):
    """Immediately before publication: anything that has kicked off moves to withheld."""
    c = doc["card"]; keep = []
    started = {g["game"] for g in doc["model_projections"]["games"]
               if dt.datetime.fromisoformat(g["kickoff_utc"]) <= now_utc}
    for r in c["rows"]:
        if r["game"] in started:
            c["withheld"].append([r["game"], f"{r['market']} {r['pick']}: kicked off before publication"])
        else:
            keep.append(r)
    for i, r in enumerate(keep, 1):
        r["rank"] = i
    c["rows"] = keep; c["rechecked_utc"] = now_utc.isoformat()
    doc["model_projections"]["games"] = [g for g in doc["model_projections"]["games"] if g["game"] not in started]
    return doc

def _chal(r):
    v = r.get("challenger_ev_blend")
    return "-" if v is None else f"{v*100:+.1f}%"

def _lead(g):
    if g.get("weather_lead_d") is None:
        return ""
    src = ", NWS fallback" if g.get("weather_source") == "api.weather.gov" else ""
    return " (forecast lead %.1f d%s)" % (g["weather_lead_d"], src)


def render(doc):
    c, raw = doc["card"], doc["model_projections"]
    run = dt.datetime.fromisoformat(c["run_utc"]).astimezone(CT)
    o = ["# SportsEdge CFB RUN IT card", "",
         f"**{c['eligibility']['state']}** — 0u · reasons: {', '.join(c['eligibility']['reasons'])}", "",
         f"Run {run:%Y-%m-%d %-I:%M %p} CT" + (f" · rechecked {dt.datetime.fromisoformat(c['rechecked_utc']).astimezone(CT):%-I:%M %p} CT" if c.get("rechecked_utc") else "")
         + f" · lines: {c.get('lines_captured')} · model sha256 {raw['model_file_sha256'][:12]}", "",
         "_All weights untested starting values. p model = raw model; p blend = 30% model / 70% market._", "",
         "## Raw model projections", "", "| Game | Kickoff | Home | Away | Margin (H) | Total | Plays/team | Weather | Inputs |",
         "|---|---|---|---|---|---|---|---|---|"]
    for g in raw["games"]:
        o.append(f"| {g['game']} | {g['kickoff_ct']} | {g['pts_home']:.1f} | {g['pts_away']:.1f} | {g['margin']:+.1f} | "
                 f"{g['total']:.1f} | {g['plays']:.1f} | {g['weather']}{_lead(g)} | {'; '.join(g['notes']) or 'none'} |")
    o += ["", "## Ranked by blended EV", "",
          "_Confidence tiers (stars / FIRE) are hidden: unvalidated EV-blend thresholds (#57 P1). Internal JSON fields are research-only._", "",
          "| # | Tier | Game | Market | Pick | Odds | Proj | p model | p mkt | p blend | EV raw | EV blend | Challenger EV blend | EV basis |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in c["rows"]:
        mk = r["market"].startswith("Prop")
        proj = "-" if r["proj"] is None else f"{r['proj']:.1f}"
        o.append(f"| {r['rank']} | unvalidated | {r['game']} | {r['market']} | {r['pick']} | "
                 f"{r['odds']:+d} | {proj} | {r['p_model']:.3f} | "
                 f"{r['p_market']:.3f}{'*' if mk else ''} | {r['p_blend']:.3f} | {r['ev_raw']*100:+.1f}% | {r['ev_blend']*100:+.1f}% | "
                 f"{_chal(r)} | {r.get('challenger_ev_basis', 'MODEL_INDEPENDENT')} |")
    o += ["", "\\* one-sided milestone price: market probability includes vig.",
          "Challenger EV blend: whole-number spreads/totals count pushes as refunds; moneylines are "
          "MARKET_ANCHORED (start from the no-vig price, move by the model-vs-market margin gap). "
          "Frozen rank and internal JSON tier fields are unchanged.", "", "## Withheld", ""]
    o += [f"- {g}: {w}" for g, w in c["withheld"]] or ["- none"]
    o += ["", "## Source receipts", ""] + [f"- {r['source']}: {r['bytes']} bytes, sha256 {r['sha256'][:16]}…" for r in c["receipts"]]
    return "\n".join(o) + "\n"

def _repo_on_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)

def freeze_ledger(doc, ledger_path, now_utc=None):
    """Append one PAPER CARD_FROZEN entry (card hash + post-recheck rows) to the CFB hash chain.

    Requires the freeze recheck to have run. Refuses a tampered chain (cfb_ledger.verify) and any
    game ID already frozen in an earlier CARD_FROZEN entry. official_counted / approved_stake_u stay 0.
    """
    _repo_on_path()
    from models.cfb import cfb_ledger as ledger
    from models.cfb import cfb_capture_store as store
    c = doc["card"]
    if not c.get("rechecked_utc"):
        raise ledger.LedgerRefused("CARD_NOT_RECHECKED_BEFORE_FREEZE")
    if c.get("eligibility", {}).get("official_counted", 0) != 0 or c.get("eligibility", {}).get("approved_stake_u", 0) != 0:
        raise ledger.LedgerRefused("CARD_NON_PAPER")
    ids = {g["game"]: str(g["cfbd_game_id"]) for g in doc["model_projections"]["games"]}
    game_ids = sorted({ids[r["game"]] for r in c["rows"] if r["game"] in ids})
    if any(r["game"] not in ids for r in c["rows"]):
        raise ledger.LedgerRefused("CARD_ROW_WITHOUT_GAME_ID")
    prior = ledger.verify(ledger_path)
    seen = {str(g) for e in prior if e.get("type") == "CARD_FROZEN" for g in e.get("game_ids", [])}
    dup = sorted(seen.intersection(game_ids))
    if dup:
        raise ledger.LedgerRefused("GAME_ALREADY_FROZEN:" + ",".join(dup))
    card_sha = sha256(json.dumps(c, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str).encode())
    rows = [r | {"cfbd_game_id": ids[r["game"]]} for r in c["rows"]]
    now = now_utc.astimezone(dt.timezone.utc) if now_utc else store.now_utc()
    return ledger.append(ledger_path, {
        "type": "CARD_FROZEN", "source": "cfb_run_it", "card_schema": c.get("schema"),
        "card_sha256": card_sha, "card_run_utc": c["run_utc"], "card_rechecked_utc": c["rechecked_utc"],
        "model_file_sha256": doc["model_projections"].get("model_file_sha256"),
        "game_ids": game_ids, "rows": json.loads(json.dumps(rows, default=str))}, now=now)

def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("intake", nargs="?"); a.add_argument("--season", type=int)
    a.add_argument("--out", default="cfb_run_it_out"); a.add_argument("--private-dir", default=None)
    a.add_argument("--allow-no-injury-feed", action="store_true")
    a.add_argument("--injuries", help="manual injury file models/cfb/injuries/<date>.json (overrides intake rows)")
    a.add_argument("--recheck", action="store_true", help="re-gate an existing --out card against the clock and re-render")
    a.add_argument("--freeze-ledger", metavar="PATH", help="append the rechecked --out card to the PAPER hash-chained ledger")
    a.add_argument("--ledger", metavar="PATH", help="alias of --freeze-ledger (run after --recheck)")
    a.add_argument("--fixture", help="offline CFBD capture JSON (tests only)")
    a.add_argument("--now", help="ISO UTC override (tests only)")
    a.add_argument("--include-postseason", action="store_true",
                   help="bowl season: also fetch CFBD postseason games (default: regular season only)")
    x = a.parse_args(argv)
    now = dt.datetime.fromisoformat(x.now) if x.now else dt.datetime.now(dt.timezone.utc)
    lp = x.freeze_ledger or x.ledger
    if lp and not x.recheck:
        _repo_on_path()
        from models.cfb import cfb_ledger as ledger
        from models.cfb import cfb_capture_store as store
        try:
            e = freeze_ledger(json.load(open(os.path.join(x.out, "cfb_run_it.json"))), lp,
                              now if x.now else None)
        except (ledger.LedgerRefused, store.CaptureRefused) as err:
            print(f"LEDGER_BLOCKED {err}", file=sys.stderr); return 2
        print(f"ledger: CARD_FROZEN seq {e['seq']} games {len(e['game_ids'])} rows {len(e['rows'])} PAPER 0u"); return 0
    if x.recheck:
        f = os.path.join(x.out, "cfb_run_it.json")
        doc = recheck(json.load(open(f)), now)
        json.dump(doc, open(f, "w"), indent=1, default=str)
        open(os.path.join(x.out, "cfb_card.md"), "w").write(render(doc))
        print(f"rechecked: {len(doc['card']['rows'])} rows remain"); return 0
    intake_raw = open(x.intake, "rb").read()
    intake = json.loads(intake_raw)
    try:
        if x.include_postseason and not x.injuries:
            # Bowl opt-outs move lines and no free injury feed exists (cfb_injury_intake): fail closed.
            raise Fail("BOWL_OPT_OUT_FILE_REQUIRED: --include-postseason needs --injuries with opt-outs as OUT")
        if x.fixture:
            cap = json.load(open(x.fixture)); wf = lambda *_: cap["_weather"]
            raw = {"fixture": open(x.fixture, "rb").read()}
            receipts = [{"source": "fixture", "bytes": len(raw["fixture"]), "sha256": sha256(raw["fixture"]),
                         "observed_utc": now.isoformat()}]
        else:
            key = os.environ.get("CFBD_API_KEY")
            if not key: raise Fail("CFBD_API_KEY_ABSENT")
            if x.private_dir is None: raise Fail("PRIVATE_DIR_REQUIRED_FOR_LIVE_CAPTURE")
            cap, raw, receipts = capture_cfbd(x.season, key, include_postseason=x.include_postseason)
            # The exact operator intake is part of the evidence, not merely a displayed timestamp.
            raw["operator_lines"] = intake_raw
            receipts.append({"source": "operator_lines", "provider": "operator_supplied",
                             "bytes": len(intake_raw), "sha256": sha256(intake_raw),
                             "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            def wf(lat, lon, kickoff_utc, game_id):
                return live_weather(lat, lon, kickoff_utc, game_id, raw, receipts)
        if not x.fixture:
            now = dt.datetime.now(dt.timezone.utc)  # actual provider observation is after the pre-fetch clock
        injf = None
        if x.injuries:
            try:
                doc_i, rec_i = INJ.load_manual(x.injuries)
            except INJ.InjuryFileError as e:
                raise Fail(str(e)) from None
            injf = (doc_i, x.injuries)
            # The original file must be in the same protected source/receipt census.
            original_injuries = open(x.injuries, "rb").read()
            raw["manual_injuries"] = original_injuries
            receipts.append({**rec_i, "bytes": len(original_injuries),
                             "sha256": sha256(original_injuries)})
        card, projs, withheld, ctx = run(intake, cap, now, wf,
                                         x.allow_no_injury_feed, injury_file=injf)
        if x.private_dir:
            os.makedirs(x.private_dir, mode=0o700, exist_ok=True)
            for name, b in raw.items():
                with open(os.path.join(x.private_dir, f"{name}.json"), "wb") as capture:
                    capture.write(b)
    except Fail as e:
        print(f"BLOCKED {e}", file=sys.stderr); return 2
    os.makedirs(x.out, exist_ok=True)
    doc = to_doc(card, projs, withheld, intake, now, receipts)
    json.dump(doc, open(os.path.join(x.out, "cfb_run_it.json"), "w"), indent=1, default=str)
    json.dump(receipts, open(os.path.join(x.out, "receipts.json"), "w"), indent=1)
    open(os.path.join(x.out, "cfb_card.md"), "w").write(render(doc))
    print(f"{len(projs)} games projected, {len(card)} +EV rows, {len(withheld)} withheld")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
