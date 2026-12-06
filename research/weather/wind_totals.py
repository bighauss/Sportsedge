"""Wind vs closing total: point-in-time weather backfill and the preregistered test.

PAPER / 0u. Measurement only: no card, ranking, probability or frozen model is touched.
Preregistration: research/weather/PREREG_wind_totals.md. Standard library only.

Subcommands
  candidates  geocode each venue's municipality (Open-Meteo geocoding, GeoNames data) into a
              venue table whose rows are CANDIDATE: the backfill refuses them until the
              operator confirms each row (status CONFIRMED).
  backfill    Open-Meteo Previous Runs, <var>_previous_day1, one call per confirmed venue and
              season. Raw JSON stays local (create-only) with its SHA-256; per-game weather
              is labelled PROVIDER_ARCHIVED_RUN_UNVERIFIED. Never reads scores or totals.
  analyze     joins outcomes and runs the preregistered regression.
"""
import argparse, csv, hashlib, json, math, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
GEO = "https://geocoding-api.open-meteo.com/v1/search"
UA = "research-weather-client/1.0"          # generic: no personal or project details
VARS = ("wind_speed_10m", "wind_gusts_10m", "precipitation", "temperature_2m")
WINDOW_HOURS = 4                            # kickoff hour + next 3
CALL_CAP = 500                              # per run; provider free tier is < 10,000/day
LABEL = "PROVIDER_ARCHIVED_RUN_UNVERIFIED"
MARKET_LABEL = "NFLVERSE_TOTAL_LINE_NOT_DRAFTKINGS"
ALPHA_NFL = 0.05 / 2                        # k = 2 confirmatory tests reserved: NFL, CFB
ALPHA_PLACEBO = 0.05
MAX_MISSING = 0.10
ET = ZoneInfo("America/New_York")

# Municipality of each 2024-25 nflverse stadium_id (lane's mapping, operator must confirm).
NFL_TOWNS = {
    "BAL00": ("Baltimore", "Maryland", "US"), "BOS00": ("Foxborough", "Massachusetts", "US"),
    "BUF00": ("Orchard Park", "New York", "US"), "CAR00": ("Charlotte", "North Carolina", "US"),
    "CHI98": ("Chicago", "Illinois", "US"), "CIN00": ("Cincinnati", "Ohio", "US"),
    "CLE00": ("Cleveland", "Ohio", "US"), "DEN00": ("Denver", "Colorado", "US"),
    "GER00": ("Munich", "Bavaria", "DE"), "GNB00": ("Green Bay", "Wisconsin", "US"),
    "JAX00": ("Jacksonville", "Florida", "US"), "KAN00": ("Kansas City", "Missouri", "US"),
    "LON00": ("London", "England", "GB"), "LON02": ("London", "England", "GB"),
    "MIA00": ("Miami Gardens", "Florida", "US"), "NAS00": ("Nashville", "Tennessee", "US"),
    "NYC01": ("East Rutherford", "New Jersey", "US"), "PHI00": ("Philadelphia", "Pennsylvania", "US"),
    "PIT00": ("Pittsburgh", "Pennsylvania", "US"), "SAO00": ("São Paulo", "São Paulo", "BR"),
    "SEA00": ("Seattle", "Washington", "US"), "SFO01": ("Santa Clara", "California", "US"),
    "TAM00": ("Tampa", "Florida", "US"), "WAS00": ("Landover", "Maryland", "US"),
    # dome / closed: placebo venues
    "ATL97": ("Atlanta", "Georgia", "US"), "DAL00": ("Arlington", "Texas", "US"),
    "DET00": ("Detroit", "Michigan", "US"), "HOU00": ("Houston", "Texas", "US"),
    "IND00": ("Indianapolis", "Indiana", "US"), "LAX01": ("Inglewood", "California", "US"),
    "MIN01": ("Minneapolis", "Minnesota", "US"), "NOR00": ("New Orleans", "Louisiana", "US"),
    "PHO00": ("Glendale", "Arizona", "US"), "VEG00": ("Paradise", "Nevada", "US"),
}
VENUE_FIELDS = ("venue_id", "name", "admin1", "country", "latitude", "longitude", "geonames_id",
                "coordinate_source", "status")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def http_get(url, params, get=None):
    full = url + "?" + urllib.parse.urlencode(params)
    if get:
        return get(full)
    req = urllib.request.Request(full, headers={"User-Agent": UA})
    for attempt in range(4):                  # transient tunnel resets only; same request
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                return r.read()
        except urllib.error.URLError:
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def kickoff_utc(gameday, gametime):
    """nflverse gameday + gametime are US Eastern local time."""
    local = datetime.strptime(f"{gameday} {gametime}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
    return local.astimezone(timezone.utc)


def lead_days(kickoff, prediction):
    """Point-in-time rule: N = max(1, ceil((K - P) / 24 h)), N <= 7 or None."""
    n = max(1, math.ceil((kickoff - prediction).total_seconds() / 86400))
    return n if n <= 7 else None


def window(kickoff):
    h0 = kickoff.replace(minute=0, second=0, microsecond=0)
    return [(h0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(WINDOW_HOURS)]


def read_games(path, seasons):
    with open(path, newline="") as f:
        return [r for r in csv.DictReader(f) if r["season"] in seasons]


# ---------------------------------------------------------------- candidates
def candidates(games, get=None, pause=1.0):
    out, seen = [], set()
    for g in games:
        sid = g["stadium_id"]
        if sid in seen:
            continue
        seen.add(sid)
        town = NFL_TOWNS.get(sid)
        row = dict.fromkeys(VENUE_FIELDS, "")
        row.update(venue_id=sid, status="CANDIDATE")
        if not town:
            row.update(coordinate_source="NO_TOWN_MAPPING", status="NO_DATA")
            out.append(row)
            continue
        name, admin1, cc = town
        res = json.loads(http_get(GEO, {"name": name, "count": 10, "language": "en",
                                        "format": "json", "countryCode": cc}, get))
        # populated places in the named state/region; the most populous one (GeoNames population)
        hits = [h for h in res.get("results") or [] if h.get("admin1") == admin1
                and str(h.get("feature_code", "")).startswith("PPL")]
        row.update(name=name, admin1=admin1, country=cc)
        if not hits:
            row.update(coordinate_source="GEOCODE_NO_POPULATED_PLACE", status="NO_DATA")
        else:
            h = max(hits, key=lambda h: h.get("population") or 0)
            row.update(latitude=h["latitude"], longitude=h["longitude"], geonames_id=h.get("id", ""),
                       coordinate_source=f"OPEN_METEO_GEOCODING_PPL_CENTROID_OF_{len(hits)}")
        out.append(row)
        time.sleep(pause)
    return out


# ---------------------------------------------------------------- backfill
def confirmed_venues(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    ok = {}
    for r in rows:
        if r["status"] != "CONFIRMED":
            continue
        lat, lon = float(r["latitude"]), float(r["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"bad coordinates for {r['venue_id']}")
        ok[r["venue_id"]] = (lat, lon)
    return ok


def write_create_only(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def parse_previous(raw, n):
    d = json.loads(raw, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    if d.get("utc_offset_seconds") != 0:
        raise ValueError("response not in GMT")
    h = d["hourly"]
    times = h["time"]
    if len(set(times)) != len(times):
        raise ValueError("duplicate hours")
    cols = {v: h[f"{v}_previous_day{n}"] for v in VARS}
    if any(len(c) != len(times) for c in cols.values()):
        raise ValueError("ragged hourly arrays")
    return {t: {v: cols[v][i] for v in VARS} for i, t in enumerate(times)}


def game_weather(series, kickoff):
    hrs = window(kickoff)
    vals = {v: [series.get(t, {}).get(v) for t in hrs] for v in VARS}
    if any(x is None for xs in vals.values() for x in xs):
        return None
    return {"wind_mean_mph": sum(vals["wind_speed_10m"]) / WINDOW_HOURS,
            "gust_max_mph": max(vals["wind_gusts_10m"]),
            "precip_sum_in": sum(vals["precipitation"]),
            "temp_mean_f": sum(vals["temperature_2m"]) / WINDOW_HOURS}


def backfill(games, venues, raw_dir, get=None, pause=1.0, cap=CALL_CAP):
    """One Previous Runs call per (venue, season). Returns (rows, manifest)."""
    groups = {}
    for g in games:
        if not venue_reliable(g):
            continue
        groups.setdefault((g["stadium_id"], g["season"]), []).append(g)
    rows, manifest, calls = [], [], 0
    for (sid, season), gs in sorted(groups.items()):
        kos = {g["game_id"]: kickoff_utc(g["gameday"], g["gametime"]) for g in gs}
        n = lead_days(min(kos.values()), min(kos.values()))      # P = K for a closing line: N = 1
        if sid not in venues:
            rows += [dict(game_id=g["game_id"], stadium_id=sid, roof=g["roof"],
                          status="NO_DATA_VENUE_NOT_CONFIRMED") for g in gs]
            continue
        if calls >= cap:
            raise RuntimeError("call cap reached")
        lat, lon = venues[sid]
        start = (min(kos.values()) - timedelta(days=1)).date().isoformat()
        end = (max(kos.values()) + timedelta(days=1)).date().isoformat()
        params = {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
                  "hourly": ",".join(f"{v}_previous_day{n}" for v in VARS), "timezone": "GMT",
                  "wind_speed_unit": "mph", "temperature_unit": "fahrenheit",
                  "precipitation_unit": "inch"}
        captured = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        raw = http_get(PREV, params, get)
        calls += 1
        digest = sha256(raw)
        name = f"prevruns_{sid}_{season}_{digest[:12]}.json"
        path = os.path.join(raw_dir, name)
        if not os.path.exists(path):
            write_create_only(path, raw)
        manifest.append({"venue_id": sid, "season": season, "params": params,
                         "captured_utc": captured, "sha256": digest, "bytes": len(raw),
                         "file": name, "label": LABEL})
        series = parse_previous(raw, n)
        for g in gs:
            w = game_weather(series, kos[g["game_id"]])
            base = dict(game_id=g["game_id"], stadium_id=sid, roof=g["roof"],
                        kickoff_utc=kos[g["game_id"]].strftime("%Y-%m-%dT%H:%MZ"),
                        lead_days=n, source_sha256=digest, label=LABEL)
            base.update(w or {}, status="OK" if w else "NO_DATA_HOURS_MISSING")
            rows.append(base)
        time.sleep(pause)
    return rows, manifest


# ---------------------------------------------------------------- statistics
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                   -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > 1e-300 else 1e-300)
            c = 1 + aa / c
            c = c if abs(c) > 1e-300 else 1e-300
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return h


def betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1 - math.exp(lb) * _betacf(b, a, 1 - x) / b


def t_two_sided_p(t, df):
    return betai(df / 2, 0.5, df / (df + t * t))


def t_quantile(p, df):
    """Upper-tail quantile by bisection: P(T > q) = p."""
    lo, hi = 0.0, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_two_sided_p(mid, df) / 2 > p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def ols_cluster(y, x, cl):
    """y = a + b x; CR1 cluster-robust SE; t with G-1 df. Returns dict for b."""
    n = len(y)
    groups = sorted(set(cl))
    G = len(groups)
    if n < 3 or G < 2:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    if sxx == 0:
        return None
    b = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y)) / sxx
    a = my - b * mx
    u = [yi - a - b * xi for xi, yi in zip(x, y)]
    # (X'X)^-1 for X = [1, x]
    s1, sx, sxx2 = n, sum(x), sum(xi * xi for xi in x)
    det = s1 * sxx2 - sx * sx
    inv = ((sxx2 / det, -sx / det), (-sx / det, s1 / det))
    meat = [[0.0, 0.0], [0.0, 0.0]]
    for g in groups:
        s0 = sum(ui for ui, c in zip(u, cl) if c == g)
        sg = sum(ui * xi for ui, xi, c in zip(u, x, cl) if c == g)
        v = (s0, sg)
        for i in range(2):
            for j in range(2):
                meat[i][j] += v[i] * v[j]
    adj = G / (G - 1) * (n - 1) / (n - 2)
    vb = adj * sum(inv[1][i] * meat[i][j] * inv[j][1] for i in range(2) for j in range(2))
    se = math.sqrt(vb)
    t = b / se if se > 0 else float("inf")
    return {"n": n, "clusters": G, "intercept": a, "slope": b, "se": se, "t": t,
            "df": G - 1, "p_two_sided": t_two_sided_p(t, G - 1)}


# ---------------------------------------------------------------- analysis
def venue_reliable(g):
    """Amendment A1: neutral-site games are excluded everywhere. The source file keys 2025's
    international games to the home team's own stadium (e.g. Dublin and Madrid games carry
    PIT00 and MIA00), so their venue, coordinates and roof cannot be trusted."""
    return g.get("location") != "Neutral"


def sample(games, weather, roofs, season):
    w = {r["game_id"]: r for r in weather}
    eligible = [g for g in games if g["season"] == season and g["roof"] in roofs and venue_reliable(g)]
    used, missing = [], 0
    for g in eligible:
        r = w.get(g["game_id"])
        if not r or r.get("status") != "OK" or g["total_line"] == "" or g["home_score"] == "":
            missing += 1
            continue
        y = float(g["home_score"]) + float(g["away_score"]) - float(g["total_line"])
        used.append((y, float(r["wind_mean_mph"]), f'{g["season"]}-{g["week"]}'))
    return used, len(eligible), missing


def analyze(games, weather):
    out = {"schema": "wind-totals-nfl-v1", "market": MARKET_LABEL, "weather_label": LABEL,
           "paper_only": True, "alpha_primary": ALPHA_NFL}
    for name, roofs, season in (("explore_2024_outdoor", {"outdoors"}, "2024"),
                                ("primary_2025_outdoor", {"outdoors"}, "2025"),
                                ("placebo_2025_dome_closed", {"dome", "closed"}, "2025")):
        used, elig, miss = sample(games, weather, roofs, season)
        fit = ols_cluster([u[0] for u in used], [u[1] for u in used], [u[2] for u in used])
        out[name] = {"eligible": elig, "missing": miss, "missing_share": miss / elig if elig else None,
                     "fit": fit}
    out["baseline_2025"] = baseline(games, weather)
    out["verdict"] = verdict(out)
    return out


def baseline(games, weather):
    """Secondary: 2024-fit wind model vs 2024 intercept-only, squared error on 2025 outdoor."""
    tr, _, _ = sample(games, weather, {"outdoors"}, "2024")
    te, _, _ = sample(games, weather, {"outdoors"}, "2025")
    fit = ols_cluster([u[0] for u in tr], [u[1] for u in tr], [u[2] for u in tr])
    if not fit or not te:
        return None
    mu = sum(u[0] for u in tr) / len(tr)
    d = [(u[0] - mu) ** 2 - (u[0] - fit["intercept"] - fit["slope"] * u[1]) ** 2 for u in te]
    return {"n": len(te), "mean_sq_err_reduction": sum(d) / len(d), "decision_use": "NONE_SECONDARY"}


def verdict(o):
    p, pl = o["primary_2025_outdoor"], o["placebo_2025_dome_closed"]
    if p["fit"] is None or p["missing_share"] is None or p["missing_share"] > MAX_MISSING:
        return "INCONCLUSIVE_COVERAGE"
    if pl["fit"] is not None and pl["fit"]["p_two_sided"] < ALPHA_PLACEBO:
        return "CONFOUNDED_PLACEBO"
    f = p["fit"]
    if f["p_two_sided"] < ALPHA_NFL:
        return "WIND_EFFECT_NOT_PRICED_NEGATIVE" if f["slope"] < 0 else "WIND_EFFECT_NOT_PRICED_POSITIVE"
    return "NO_EVIDENCE_MARKET_UNDERADJUSTS"


# ---------------------------------------------------------------- CLI
def _write_csv(path, rows, fields=None):
    fields = fields or sorted({k for r in rows for k in r})
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidates")
    c.add_argument("--games", required=True)
    c.add_argument("--out", required=True)
    b = sub.add_parser("backfill")
    b.add_argument("--games", required=True)
    b.add_argument("--venues", required=True)
    b.add_argument("--raw-dir", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--manifest", required=True)
    a = sub.add_parser("analyze")
    a.add_argument("--games", required=True)
    a.add_argument("--weather", required=True)
    a.add_argument("--out", required=True)
    x = ap.parse_args(argv)
    games = read_games(x.games, {"2024", "2025"})
    if x.cmd == "candidates":
        _write_csv(x.out, candidates(games), VENUE_FIELDS)
    elif x.cmd == "backfill":
        os.makedirs(x.raw_dir, mode=0o700, exist_ok=True)
        cols = ("game_id", "season", "week", "gameday", "gametime", "stadium_id", "roof", "location")
        games = [{k: g[k] for k in cols} for g in games]          # no scores or totals here
        rows, man = backfill(games, confirmed_venues(x.venues), x.raw_dir)
        _write_csv(x.out, rows)
        with open(x.manifest, "w") as f:
            json.dump(man, f, indent=1)
    else:
        with open(x.weather, newline="") as f:
            res = analyze(games, list(csv.DictReader(f)))
        with open(x.out, "w") as f:
            json.dump(res, f, indent=1)
        print(res["verdict"])


if __name__ == "__main__":
    sys.exit(main())
