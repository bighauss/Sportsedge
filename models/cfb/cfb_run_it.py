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
DraftKings milestone props are one-sided (over only). The offer and any
model forecast are retained in prop_coverage. The quoted implied probability
includes vig, and these rows are ineligible for ranking and grading.
Keys are never printed; raw captures are written only to --private-dir.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, math, os, re, subprocess, sys, unicodedata, urllib.request, urllib.parse, uuid
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cfb_model as M  # production model, imported unchanged
import cfb_injury_intake as INJ

CT = ZoneInfo("America/Chicago")
MODEL_SHA256_PIN = "1f24cf1a925147a1601d0ba2f04ada30c4cf25173ab6df73bcb16016cff735be"  # exact file bytes (owner: keep)

LEGACY_INPUT_STAMP = "LEGACY_INPUTS_POINT_IN_TIME_GUARDS_BYPASSED"

# ---------------------------------------------------------------- lineage (audit F2)
RUNNER_ID = "cfb_run_it"
RUNNER_VERSION = "1"
LINEAGE_FIELDS = ("runner_id", "runner_version", "git_sha", "run_id", "forecast_created_at",
                  "forecast_cutoff_utc", "cutoff_source", "model_file_sha256", "input_sha256",
                  "ctx_inputs_sha256", "runner_sha256", "picks_adapter_sha256")
RUNNER_FILE = os.path.abspath(__file__)
PICKS_ADAPTER_FILE = os.path.join(os.path.dirname(RUNNER_FILE), "cfb_run_it_picks.py")

def _git_sha():
    """Commit identity comes from the repository itself. An environment claim
    (SPORTSEDGE_GIT_SHA) is corroboration only: it must agree with the
    checked-out HEAD, and it never suffices on its own -- otherwise any
    caller could stamp any reviewed identity onto unreviewed code.
    GITHUB_SHA is deliberately NOT a claim: it is the Actions platform's
    workflow-run SHA (for pull_request events, the synthetic merge commit),
    while this repo's workflows check out the PR head -- the two legitimately
    differ, and treating it as a claim fails lineage closed in every CI run."""
    claimed = {os.environ.get(v, "").strip() for v in ("SPORTSEDGE_GIT_SHA",)}
    claimed.discard("")
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        r = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=5)
        head = r.stdout.strip() or None
    except Exception:
        head = None
    if claimed and (head is None or claimed != {head}):
        return None
    return head

def _sha256_file(path):
    return sha256(open(path, "rb").read())

def run_lineage(now_utc, observed_max=None):
    """Identity of this emission. Fail closed: without a commit stamp the output
    cannot be tied to reviewed code, so nothing emits.

    forecast_cutoff_utc is the programme's data cutoff for the run: the latest
    input observation time available to it (capture/fetch receipt times, intake
    capture time, aggregate stamp maxima) -- the moment after which no input
    the run consumed was observed. When a run carries no observation times at
    all, the cutoff falls back to the creation time and cutoff_source says so
    (CREATED_FALLBACK); a fallback cutoff is a label, not evidence.

    git_sha names the reviewed commit, but an uncommitted edit to the runner
    would still stamp it -- so runner_sha256 / picks_adapter_sha256 bind the
    emission to the exact code bytes that executed (runner + picks adapter)."""
    sha = _git_sha()
    if not sha:
        raise Fail("LINEAGE_GIT_SHA_UNAVAILABLE")
    try:
        runner_hash = _sha256_file(RUNNER_FILE)
        adapter_hash = _sha256_file(PICKS_ADAPTER_FILE)
    except OSError:
        raise Fail("LINEAGE_CODE_HASH_UNAVAILABLE")
    if observed_max is not None:
        cutoff, cutoff_source = observed_max, "OBSERVED_MAX"
    else:
        cutoff, cutoff_source = now_utc, "CREATED_FALLBACK"
    return {"runner_id": RUNNER_ID, "runner_version": RUNNER_VERSION, "git_sha": sha,
            "run_id": uuid.uuid4().hex, "forecast_created_at": now_utc.isoformat(),
            "forecast_cutoff_utc": cutoff.isoformat(), "cutoff_source": cutoff_source,
            "runner_sha256": runner_hash, "picks_adapter_sha256": adapter_hash,
            "model_file_sha256": sha256(open(M.__file__, "rb").read())}

def require_lineage(rec):
    missing = [k for k in LINEAGE_FIELDS if not rec.get(k)]
    if missing:
        raise Fail("LINEAGE_MISSING:" + ",".join(missing))
    return rec

# ---------------------------------------------------------------- aggregate vintage (audit F1)
AGGREGATE_VINTAGE_TOLERANCE_GAMES = 0

def refuse_post_cutoff_completions(games, now_utc):
    """A capture whose content postdates its clock is not a point-in-time capture:
    a game marked completed whose kickoff is at/after run time could only be known
    after the fact. Refuse the whole capture, in every mode (fixture included)."""
    for g in games:
        if not g.get("completed"): continue
        try:
            ko = dt.datetime.fromisoformat(str(g.get("startDate")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            raise Fail(f"CAPTURE_VINTAGE_UNVERIFIABLE: completed game {g.get('id')} has no parseable kickoff")
        if ko >= now_utc:
            raise Fail(f"CAPTURE_VINTAGE_POST_CUTOFF: completed game {g.get('id')} kicked off "
                       f"{ko.isoformat()} at/after run time {now_utc.isoformat()}")

AGGREGATE_VINTAGE_TIMESTAMP_FIELDS = ("captured_at", "capturedAt", "retrieved_at", "fetched_at",
                                      "observed_utc", "observed_at", "as_of", "asOf", "as_of_utc",
                                      "updated_at", "updatedAt", "timestamp", "vintage_utc")

# A closed field-name allowlist cannot be the whole rule: a datelike key the
# list does not name (lastUpdated, fetchedDate, ...) would otherwise sail past
# as merely unverified. Any key that LOOKS like a date/time stamp is treated
# as one and subjected to the same cutoff check.
DATELIKE_KEY_RE = re.compile(r"(_at|_utc|_date|date_|as_of|updated|timestamp)", re.IGNORECASE)

def _stamp_fields(row):
    """Every (field, raw) vintage/timestamp evidence a row carries: the named
    allowlist plus any other key matching the datelike pattern."""
    out, seen = [], set()
    for f in AGGREGATE_VINTAGE_TIMESTAMP_FIELDS:
        if row.get(f) is not None:
            out.append((f, row.get(f)))
            seen.add(f)
    for k, v in row.items():
        if k not in seen and v is not None and DATELIKE_KEY_RE.search(k):
            out.append((k, v))
    return out

def _vintage_timestamp(row):
    """(field, raw) for the first vintage/timestamp field the row carries, else (None, None)."""
    stamps = _stamp_fields(row)
    return stamps[0] if stamps else (None, None)

def _parse_vintage_ts(raw):
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None  # a naive stamp cannot be ordered against the cutoff

def aggregate_vintage_withheld(adv, gp, now_utc=None):
    """Reconcile each advanced row's own games claim against the point-in-time count
    derived from the schedule. Tolerance is zero games: both counts describe the same
    CFBD snapshot, so any divergence means the aggregate's vintage is not the
    schedule's vintage and its content cannot be shown to precede the forecast
    cutoff. The count is only a proxy, so EVERY vintage/timestamp field a row
    carries is also checked directly against the forecast cutoff, and the
    LATEST stamp governs: one future stamp among past ones still means the
    row's content may postdate the cutoff. A stamp that cannot be parsed and
    ordered withholds the row. Rows carrying no claim and no stamp have
    nothing to reconcile; the computed count governs them (and a team with no
    countable games is withheld as unknown), but they are stamped
    UNVERIFIED_VINTAGE (see aggregate_vintage_unverified)."""
    bad = {}
    for r in adv:
        team = r.get("team")
        if now_utc is not None:
            stamps = _stamp_fields(r)
            if stamps:
                parsed, unparseable = [], None
                for f, raw in stamps:
                    t = _parse_vintage_ts(raw)
                    if t is None:
                        unparseable = (f, raw)
                        break
                    parsed.append((f, raw, t))
                if unparseable is not None:
                    f, raw = unparseable
                    bad[team] = f"aggregate vintage field {f}={raw!r} is not a parseable aware timestamp"
                    continue
                f, raw, t = max(parsed, key=lambda x: x[2])
                if t >= now_utc:
                    bad[team] = (f"aggregate vintage field {f}={raw!r} at/after forecast cutoff "
                                 f"{now_utc.isoformat()}")
                    continue
        claimed = r.get("games")
        if claimed is None: continue
        if type(claimed) is bool or not isinstance(claimed, (int, float)) \
                or not float(claimed).is_integer() or claimed < 0:
            bad[team] = f"aggregate games claim {claimed!r} is not a non-negative integer"
        elif team not in gp:
            bad[team] = f"aggregate claims {int(claimed)} games but no completed game is countable before run time"
        elif abs(int(claimed) - gp[team]) > AGGREGATE_VINTAGE_TOLERANCE_GAMES:
            bad[team] = f"aggregate claims {int(claimed)} games vs {gp[team]} completed before run time"
    return bad

def aggregate_vintage_unverified(adv, bad):
    """Teams whose aggregate rows carry NO vintage evidence at all: no games claim
    to reconcile and no timestamp to check against the cutoff. The schedule-derived
    count still governs their games figure, but the row is stamped
    UNVERIFIED_VINTAGE and the team is surfaced on the card, so the substitution
    is never silent."""
    out = {}
    for r in adv:
        team = r.get("team")
        if team in bad or team in out: continue
        if r.get("games") is None and not _stamp_fields(r):
            out[team] = "no games claim and no vintage timestamp on the aggregate row"
    return out

def no_fitted_support(game, teams, fbs):
    return any(str(game.get(side + "Classification", "")).lower() == "fcs"
               for side in ("home", "away")) or any(t not in fbs and str(game.get(side + "Classification", "")).lower() != "fbs"
                             for side, t in zip(("away", "home"), teams))

def home_market_ml_band(line):
    prices = [line.get(k) for k in ("homeMoneyline", "awayMoneyline")]
    if not all(type(p) in (int, float) and abs(p) >= 100 for p in prices):
        return None, False
    p, _ = M.novig(*prices)
    return p, 0.60 <= round(p, 12) <= 0.80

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

def _input_sha256(obj):
    """Per-row lineage: hash of the exact inputs a record was derived from."""
    return sha256(json.dumps(obj, sort_keys=True, default=str).encode())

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


def capture_cfbd(season, key, fetch=http_bytes):
    """Returns (parsed capture, raw bytes by source, receipts). Raw bytes are kept for the
    private archive; receipts (sha256, bytes, observed time) are public."""
    q = lambda p, **kw: f"{CFBD}{p}?" + urllib.parse.urlencode(kw)
    eps = {
        "games": q("/games", year=season, seasonType="regular", classification="fbs"),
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
    if "advanced__ACC" in raw:
        # Split capture must cover the whole FBS league CFBD itself lists, or league means
        # would silently come from a partial league (e.g. an unrecognized conference code).
        fbs = {t.get("school") for t in out.get("teams", []) if isinstance(t, dict)}
        have = {r["team"] for r in out["advanced"]}
        if not fbs or not fbs <= have:
            raise Fail("CFBD_advanced_BLOCKED:ValueError")
    return out, raw, receipts

def weather_url(lat, lon):
    return "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "hourly": "wind_speed_10m,precipitation,snowfall",
        "wind_speed_unit": "mph", "timezone": "UTC", "forecast_days": 3})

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

def with_games(adv, gp, status=None):
    """Copies of advanced rows with an explicit `games` count; rows lacking a count are left
    without one and flagged by the caller (no estimate is inserted). When the caller
    supplies the per-team vintage status map, each copy is stamped with it, so a
    schedule-derived count substituted for an evidence-free row is labelled
    UNVERIFIED_VINTAGE rather than masquerading as the row's own verified claim."""
    out = []
    for r in adv:
        r2 = dict(r)
        if gp.get(r["team"]):
            r2["games"] = gp[r["team"]]
        if status is not None:
            r2["vintage_status"] = status.get(r["team"], "VERIFIED")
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
def _capture_vintage(capture_observed_utc, now_utc):
    """Classify the capture-level fetch time as vintage evidence.

    Live CFBD advanced payloads carry no per-row timestamp, so the capture's
    own fetch time (the advanced receipts' observed_utc, threaded in by main)
    is the only vintage evidence most live rows have. Returns (state, when):
    state is "OK" (fetch precedes the cutoff: stamp-less rows may be stamped
    CAPTURE_VERIFIED from it), "POST_CUTOFF" (fetch at/after the cutoff: rows
    with no evidence of their own cannot be shown point-in-time and are
    withheld), or None (no usable capture time: rows stay UNVERIFIED_VINTAGE)."""
    if capture_observed_utc is None:
        return None, None
    if isinstance(capture_observed_utc, dt.datetime):
        t = capture_observed_utc if capture_observed_utc.tzinfo else None
    else:
        t = _parse_vintage_ts(capture_observed_utc)
    if t is None:
        return None, None
    return ("POST_CUTOFF", t) if t >= now_utc else ("OK", t)

def run(intake, cap, now_utc, weather_fetch=fetch_weather, allow_no_injury_feed=False, legacy_inputs=False,
        injury_file=None, quarantine_unsupported=True, capture_observed_utc=None):
    if sha256(open(M.__file__, "rb").read()) != MODEL_SHA256_PIN:
        raise Fail("FROZEN_MODEL_FILE_SHA_DRIFT")
    refuse_post_cutoff_completions(cap["games"], now_utc)
    capture_state, capture_when = _capture_vintage(capture_observed_utc, now_utc)
    if legacy_inputs:
        adv, vintage_bad, unverified = cap["advanced"], {}, {}
        observed_max = None
    else:
        gp = games_played(cap["games"], now_utc)
        vintage_bad = aggregate_vintage_withheld(cap["advanced"], gp, now_utc)
        unverified = aggregate_vintage_unverified(cap["advanced"], vintage_bad)
        if capture_state == "POST_CUTOFF":
            for t in list(unverified):
                vintage_bad[t] = (f"capture fetch time {capture_when.isoformat()} at/after forecast "
                                  f"cutoff {now_utc.isoformat()} and the aggregate row carries no "
                                  f"vintage evidence of its own")
            unverified = {}
        status = {r["team"]: ("WITHHELD" if r["team"] in vintage_bad else
                              "CAPTURE_VERIFIED" if r["team"] in unverified and capture_state == "OK" else
                              "UNVERIFIED_VINTAGE" if r["team"] in unverified else "VERIFIED")
                  for r in cap["advanced"]}
        if capture_state == "OK":
            unverified = {}
        adv = with_games(cap["advanced"], gp, status)
        obs = [t for r in cap["advanced"] if r["team"] not in vintage_bad
               for _, raw in _stamp_fields(r) for t in [_parse_vintage_ts(raw)] if t is not None]
        if capture_state == "OK":
            obs.append(capture_when)
        observed_max = max(obs) if obs else None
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
    ctx = {"adv": M.by(adv, "team"),
           "lm": M.league_means([r for r in adv if r["team"] not in vintage_bad]),
           "aggregate_vintage_withheld": vintage_bad,
           "aggregate_vintage_unverified": unverified,
           "talent": M.by(cap["talent"], "team"), "ret": M.by(cap["returning"], "team"),
           "ratings": sp_relative(cap["ratings"]), "teams": M.by(cap["teams"], "school"),
           "venues": {}, "injuries": inj, "weather": {}, "rest": {}, "cross": {}, "usage": []}
    ctx["observed_max_utc"] = observed_max.isoformat() if observed_max is not None else None
    # ctx_inputs_sha256 (audit C2): input_sha256 binds only the game, the line
    # and the two teams' aggregate rows, but the model also reads the league
    # means (a function of EVERY team's row), talent/returning, ratings,
    # injuries, rest, cross and usage -- and prop forecasts derive from the
    # team-volume and player tables. The base digest covers all of those;
    # each game's hash folds in its own weather entry on top of the base.
    ptable_all, vol_all = player_table(cap), team_volume(cap["team_stats"])
    ctx_base_digest = _input_sha256({
        "adv": ctx["adv"], "lm": ctx["lm"], "talent": ctx["talent"], "ret": ctx["ret"],
        "ratings": ctx["ratings"], "teams": ctx["teams"], "venues": ctx["venues"],
        "injuries": ctx["injuries"], "rest": ctx["rest"], "cross": ctx["cross"],
        "usage": ctx["usage"], "team_volume": vol_all,
        "player_table": sorted([[t, pid, row] for (t, pid), row in ptable_all.items()])})
    ctx["ctx_inputs_base_sha256"] = ctx_base_digest
    base_ctx_hash = _input_sha256({"ctx_inputs_base": ctx_base_digest, "weather": None})
    games_by_pair = {}
    for g in cap["games"]:
        if g.get("completed"): continue
        k = (g["awayTeam"], g["homeTeam"])
        games_by_pair[k] = None if k in games_by_pair else g     # duplicate pair -> unusable
    games_by_pair = {k: v for k, v in games_by_pair.items() if v is not None}
    ptable, vol = ptable_all, vol_all
    rows, projs, withheld, meta = [], [], [], {}
    fbs = {t["school"] for t in cap["teams"] if t.get("school")}
    if legacy_inputs:
        print(LEGACY_INPUT_STAMP, file=sys.stderr)
    props = intake.get("props", [])
    coverage = [{**p, "reason": "NO_ELIGIBLE_GAME", "selection_eligible": False} for p in props]
    for p, record in zip(props, coverage):
        record["input_sha256"] = _input_sha256(p)  # the offer this record derives from
        record["ctx_inputs_sha256"] = base_ctx_hash  # refined to the game's hash when matched below
    ctx["prop_coverage"] = coverage
    for record in coverage:
        if not quarantine_unsupported:
            record["support_quarantine"] = "DISABLED_RESEARCH_ONLY"
        if legacy_inputs:
            record["input_integrity"] = LEGACY_INPUT_STAMP
    for L in intake["lines"]:
        label = f"{L['awayTeam']} @ {L['homeTeam']}"
        A, H = resolve(L["awayTeam"]), resolve(L["homeTeam"])
        if not A or not H:
            withheld.append((label, "team not in CFBD FBS advanced stats (FCS or unmatched name); NO_FITTED_SUPPORT")); continue
        if not legacy_inputs:
            bad = [f"{t}: {', '.join(missing_adv(ctx['adv'][t]))}" for t in (A, H) if missing_adv(ctx["adv"][t])]
            bad += [f"{t}: games played unknown" for t in (A, H) if not ctx["adv"][t].get("games")]
            if bad:
                withheld.append((label, "required input missing -> " + "; ".join(bad))); continue
            vint = [f"{t}: {vintage_bad[t]}" for t in (A, H) if t in vintage_bad]
            if vint:
                withheld.append((label, "AGGREGATE_VINTAGE_UNVERIFIABLE -> " + "; ".join(vint))); continue
        g = games_by_pair.get((A, H))
        if not g:
            why = "home/away orientation mismatch with CFBD" if games_by_pair.get((H, A)) else "no CFBD game record"
            withheld.append((label, why)); continue
        if quarantine_unsupported and no_fitted_support(g, (A, H), fbs):
            withheld.append((label, "NO_FITTED_SUPPORT: school outside FBS rating population")); continue
        if L.get("cfbd_game_id") is not None and str(L["cfbd_game_id"]) != str(g["id"]):
            withheld.append((label, f"intake game id {L['cfbd_game_id']} != CFBD {g['id']}")); continue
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
            ctx["weather"][g["id"]] = {**w, "gameId": g["id"], "roof": "open"}
        line = dict(L, homeTeam=H, awayTeam=A)
        try:
            pj = M.run_game(g, ctx)
        except Exception as e:
            withheld.append((label, f"model error: {e}")); continue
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
        if not quarantine_unsupported:
            pj["notes"].append("NO_FITTED_SUPPORT_QUARANTINE_DISABLED")
        if legacy_inputs:
            pj["notes"].append(LEGACY_INPUT_STAMP)
        pj["market_home_ml_p"], pj["mid_favourite_ml_band"] = home_market_ml_band(line)
        # Per-row lineage: hash the exact forecast inputs (game record, both
        # teams' shaped aggregate rows -- vintage_status included, so the
        # hash changes if a row's vintage classification changes -- and the
        # priced line). The game's card rows carry the same hash, the same
        # ctx-wide hash, and the same vintage statuses.
        pj["input_sha256"] = _input_sha256({
            "game": g, "line": line,
            "adv": [ctx["adv"][t] for t in (A, H)]})
        pj["ctx_inputs_sha256"] = _input_sha256({
            "ctx_inputs_base": ctx_base_digest, "weather": ctx["weather"].get(g["id"])})
        pj["vintage_status"] = ({t: ctx["adv"][t].get("vintage_status") for t in (A, H)}
                                if not legacy_inputs else {})
        projs.append(pj)
        start = len(rows)
        rows += M.price_game(pj, line)
        for row in rows[start:]:
            row["input_sha256"] = pj["input_sha256"]
            row["ctx_inputs_sha256"] = pj["ctx_inputs_sha256"]
            row["vintage_status"] = pj["vintage_status"]
            if row["market"] == "ML":
                row["market_home_ml_p"] = pj["market_home_ml_p"]
                row["mid_favourite_ml_band"] = pj["mid_favourite_ml_band"]
        for mk, need in (("homeTT", f"{H} team total"), ("awayTT", f"{A} team total")):
            if line.get(mk) is None: withheld.append((label, f"{need}: no line in intake"))
        # One-sided milestones have no no-vig pair, so keep them out of the ranker.
        for p, record in zip(props, coverage):
            if resolve(p["away"]) != A or resolve(p["home"]) != H: continue
            record["cfbd_game_id"] = g["id"]
            record["ctx_inputs_sha256"] = pj["ctx_inputs_sha256"]
            try:
                prop_line, prop_odds = float(p["line"]), float(p["overOdds"])
                valid_quote = (math.isfinite(prop_line) and prop_line >= 0
                               and math.isfinite(prop_odds) and abs(prop_odds) >= 100
                               and prop_odds.is_integer()
                               and type(p["line"]) is not bool and type(p["overOdds"]) is not bool)
            except (KeyError, TypeError, ValueError, OverflowError):
                valid_quote = False
            if not valid_quote:
                record["reason"] = "INVALID_ONE_SIDED_QUOTE"
                withheld.append((label, "one-sided prop: invalid line or American odds")); continue
            hit = match_player(p["player"], (A, H), ptable, p.get("truncated", False))
            if not hit:
                record["reason"] = "PLAYER_IDENTITY_UNRESOLVED"
                withheld.append((label, f"prop {p['player']} {p['market']}: player identity not unique in CFBD")); continue
            team, pid = hit; player = ptable[hit]["name"]
            record["player_id"] = pid
            u = usage_row(player, team, p["market"], ptable[hit], vol)
            if not u:
                record["reason"] = "NO_SEASON_USAGE"
                withheld.append((label, f"prop {player} {p['market']}: no season usage")); continue
            mm, why = M.project_prop({"team": team, "market": p["market"], **u}, pj, ctx)
            if not math.isfinite(mm) or mm < 0:
                record["reason"] = "INVALID_MODEL_MEAN"
                withheld.append((label, f"prop {player} {p['market']}: invalid model mean")); continue
            sd_f = M.PROP_SD_FRAC.get(p["market"], 0.45)
            p_imp = M.imp(prop_odds)
            sd_line = max(1.0, sd_f * prop_line)
            mkt_mean = prop_line + sd_line * M.N.inv_cdf(min(max(p_imp, 1e-4), 1 - 1e-4))
            # P0 independent projections (#57): the forecast mean is the model's own projection.
            # The DK-implied mean is kept only as a comparison diagnostic, never as an input.
            mean = mm
            po = M.pgt(mean, prop_line, max(1.0, sd_f * mean))
            record.update(reason="ONE_SIDED_PROP_NO_NOVIG_PAIR", model_mean=mm, model_p_at_line=po,
                          market_implied_p_with_vig=p_imp, market_implied_mean_diagnostic=mkt_mean,
                          projection_reason=why)
    card = M.finalize(rows)
    for row in card:
        row.pop("stars", None)
        row.pop("flames", None)
        if not quarantine_unsupported:
            row["support_quarantine"] = "DISABLED_RESEARCH_ONLY"
        if legacy_inputs:
            row["input_integrity"] = LEGACY_INPUT_STAMP
    if legacy_inputs:
        withheld = [(label, why + "; " + LEGACY_INPUT_STAMP) for label, why in withheld]
    return card, projs, withheld, ctx

INJURY_MAX_AGE_H = 6

def eligibility(intake, now_utc, teams=(), aggregate_vintage_unverified=()):
    """Card-level eligibility. This runner never emits official wagers: the model is unvalidated.
    Reasons are listed so a missing input is never mistaken for a model finding."""
    reasons = ["MODEL_UNVALIDATED_PAPER_0U"]
    if aggregate_vintage_unverified:
        reasons.append("AGGREGATE_VINTAGE_UNVERIFIED: " + ", ".join(sorted(aggregate_vintage_unverified)))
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

def _observed_max(receipts, intake, extra):
    """Latest input observation time available to the run, or None: capture /
    fetch receipt times, the intake's own capture time when it is a parseable
    aware timestamp, and the run's aggregate stamp maximum (extra)."""
    cands = []
    for r in receipts or ():
        if isinstance(r, dict):
            t = _parse_vintage_ts(r.get("observed_utc"))
            if t is not None:
                cands.append(t)
    if isinstance(intake, dict):
        t = _parse_vintage_ts(intake.get("captured"))
        if t is not None:
            cands.append(t)
    if extra is not None:
        t = extra if isinstance(extra, dt.datetime) else _parse_vintage_ts(extra)
        if t is not None and t.tzinfo:
            cands.append(t)
    return max(cands) if cands else None

def to_doc(card, projs, withheld, intake, now_utc, receipts, *, prop_coverage=(),
           aggregate_vintage_unverified=(), observed_max_utc=None):
    """Two separate records: raw model projections and the market-adjusted card."""
    lineage = run_lineage(now_utc, _observed_max(receipts, intake, observed_max_utc))
    raw = []
    for p in projs:
        rec = {"game": f"{p['away']} @ {p['home']}", "cfbd_game_id": p["game"]["id"], "kickoff_utc": p["kickoff_utc"],
               "kickoff_ct": p["kickoff_ct"], "pts_home": p["pts_home"], "pts_away": p["pts_away"],
               "margin": p["margin"], "total": p["total"], "plays": p["plays"], "ratings_pts": p["ratings_pts"],
               "matchup_pts": p["matchup_pts"], "hfa": p["hfa"], "weather": p["weather"], "notes": p["notes"],
               "market_home_ml_p": p.get("market_home_ml_p"), "mid_favourite_ml_band": p.get("mid_favourite_ml_band", False),
               "vintage_status": p.get("vintage_status"),
               "input_sha256": p["input_sha256"], "ctx_inputs_sha256": p["ctx_inputs_sha256"]}
        rec.update(lineage)
        raw.append(require_lineage(rec))
    ko = {r["game"]: r["kickoff_utc"] for r in raw}
    rows = []
    import cfb_push_challenger as CH
    for r in card:
        r = {k: v for k, v in r.items() if k not in ("p_blend", "ev_blend", "stars", "flames")} | {
            "p_blend": r["p_blend"], "ev_blend": r["ev_blend"], "kickoff_utc": ko.get(r["game"])}
        # Nov 29 2026: show the push-aware / market-anchored challenger beside the frozen row.
        # Frozen p/EV/rank are untouched; unvalidated tiers are not serialized.
        c = CH.reprice(r)
        r.update({k: c[k] for k in c if k.startswith("challenger_")})
        r.update(lineage)
        rows.append(require_lineage(r))
    coverage = []
    for rec in prop_coverage:
        rec = {**rec, **lineage}
        coverage.append(require_lineage(rec))
    return {"model_projections": {"schema": "sportsedge-cfb-run-it-raw-v1",
                                  "model_file_sha256": sha256(open(M.__file__, "rb").read()),
                                  "run_utc": now_utc.isoformat(), "lineage": lineage, "games": raw},
            "card": {"schema": "sportsedge-cfb-run-it-card-v1", "run_utc": now_utc.isoformat(),
                     "lineage": lineage,
                     "lines_captured": intake.get("captured"), "eligibility": eligibility(intake, now_utc, [t for p in projs for t in (p["away"], p["home"])], aggregate_vintage_unverified),
                     "receipts": receipts, "rows": rows, "withheld": [list(w) for w in withheld],
                     "prop_coverage": coverage}}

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
                 f"{g['total']:.1f} | {g['plays']:.1f} | {g['weather']} | {'; '.join(g['notes']) or 'none'} |")
    o += ["", "## Ranked by blended EV", "",
          "_Confidence tiers (stars / FIRE) are suppressed because the EV-blend thresholds are untested._", "",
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
          "Frozen rank is unchanged; tier fields are excluded from new card JSON.", "", "## Withheld", ""]
    o += [f"- {g}: {w}" for g, w in c["withheld"]] or ["- none"]
    if c.get("prop_coverage"):
        o += ["", f"One-sided prop coverage: {len(c['prop_coverage'])} offers, all excluded from ranking."]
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
    a.add_argument("--no-quarantine-unsupported", action="store_true", help="research-only diagnostic override for unsupported ratings")
    a.add_argument("--injuries", help="manual injury file models/cfb/injuries/<date>.json (overrides intake rows)")
    a.add_argument("--recheck", action="store_true", help="re-gate an existing --out card against the clock and re-render")
    a.add_argument("--freeze-ledger", metavar="PATH", help="append the rechecked --out card to the PAPER hash-chained ledger")
    a.add_argument("--ledger", metavar="PATH", help="alias of --freeze-ledger (run after --recheck)")
    a.add_argument("--fixture", help="offline CFBD capture JSON (tests only)")
    a.add_argument("--now", help="ISO UTC override (tests only)")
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
    capture_observed = None  # live captures set this from the advanced receipts below
    try:
        if x.fixture:
            cap = json.load(open(x.fixture)); wf = lambda *_: cap["_weather"]
            raw = {"fixture": open(x.fixture, "rb").read()}
            receipts = [{"source": "fixture", "bytes": len(raw["fixture"]), "sha256": sha256(raw["fixture"]),
                         "observed_utc": now.isoformat()}]
        else:
            key = os.environ.get("CFBD_API_KEY")
            if not key: raise Fail("CFBD_API_KEY_ABSENT")
            if x.private_dir is None: raise Fail("PRIVATE_DIR_REQUIRED_FOR_LIVE_CAPTURE")
            cap, raw, receipts = capture_cfbd(x.season, key)
            # The advanced aggregate's own fetch time is the capture-level
            # vintage evidence for its (timestamp-less) rows.
            adv_obs = [_parse_vintage_ts(r.get("observed_utc")) for r in receipts
                       if r.get("source", "").startswith("advanced")]
            adv_obs = [t for t in adv_obs if t is not None]
            capture_observed = max(adv_obs) if adv_obs else None
            # The exact operator intake is part of the evidence, not merely a displayed timestamp.
            raw["operator_lines"] = intake_raw
            receipts.append({"source": "operator_lines", "provider": "operator_supplied",
                             "bytes": len(intake_raw), "sha256": sha256(intake_raw),
                             "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            def wf(lat, lon, kickoff_utc, game_id):
                source = f"weather_game_{game_id}"
                if source in raw:
                    raise Fail("DUPLICATE_WEATHER_GAME_ID")
                # Store original bytes before parsing; a malformed source still has a receipt.
                body = http_bytes(weather_url(lat, lon))
                raw[source] = body
                receipts.append({"source": source, "provider": "open-meteo.com",
                                 "game_id": game_id, "bytes": len(body), "sha256": sha256(body),
                                 "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
                return weather_values(json.loads(body), kickoff_utc)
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
                                         x.allow_no_injury_feed, injury_file=injf,
                                         quarantine_unsupported=not x.no_quarantine_unsupported,
                                         capture_observed_utc=capture_observed)
        if x.private_dir:
            os.makedirs(x.private_dir, mode=0o700, exist_ok=True)
            for name, b in raw.items():
                with open(os.path.join(x.private_dir, f"{name}.json"), "wb") as capture:
                    capture.write(b)
    except Fail as e:
        print(f"BLOCKED {e}", file=sys.stderr); return 2
    os.makedirs(x.out, exist_ok=True)
    doc = to_doc(card, projs, withheld, intake, now, receipts, prop_coverage=ctx["prop_coverage"],
                 aggregate_vintage_unverified=ctx["aggregate_vintage_unverified"],
                 observed_max_utc=ctx.get("observed_max_utc"))
    json.dump(doc, open(os.path.join(x.out, "cfb_run_it.json"), "w"), indent=1, default=str)
    json.dump(receipts, open(os.path.join(x.out, "receipts.json"), "w"), indent=1)
    open(os.path.join(x.out, "cfb_card.md"), "w").write(render(doc))
    print(f"{len(projs)} games projected, {len(card)} +EV rows, {len(withheld)} withheld")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
