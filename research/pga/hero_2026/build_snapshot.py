"""Build a PGA pregame skill snapshot for the Hero 2026 field from OTIS Golf public player pages.

OTIS Golf (https://otisgolf.com) restates published PGA TOUR ShotLink season statistics; its
terms (https://otisgolf.com/terms, reviewed 2 Dec 2026) say the data is free, ask for attribution
and no bulk hammering; robots.txt allows all agents. 20 pages were read once, 3 s apart.

Pre-registered construction (fixed before any simulation was run; NOT fitted):
  * component c in {OTT, APP, ARG, PUTT}: recency-weighted season mean, weight w_s * n_s with
    w = {2026: 1.0, 2025: 0.5, 2024: 0.25}, n_s = measured rounds.
  * reliability shrink toward 0 (tour average): R_c = N_c / (N_c + k_c), N_c = sum w_s n_s,
    k = OTT 8.7, APP 30, ARG 39, PUTT 48 (sg-reliability study cited in Issue #57 comment 7345247556).
  * round_sd: within-event SD of 18-hole stroke-play scores (last <=40 starts on the page),
    pooled across the 19 players with data, then per-player shrink with k_sd = 40 df.
    Within-event SD still contains day-to-day course variance shared by the field -> conservative.
  * no course-fit adjustment (no validated free course model); no recent-form blend in base case.
A player without any measured SG in 2024-2026 is left MISSING (never imputed).
"""
import hashlib, json, math, os, re, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))
from research.pga.hero_2026 import field as F  # noqa: E402

SEASON_W = {"2026": 1.0, "2025": 0.5, "2024": 0.25}
K_BASE = {"sg_ott": 8.7, "sg_app": 30.0, "sg_arg": 39.0, "sg_putt": 48.0}
K_REGULARS = {"sg_ott": 14.0, "sg_app": 45.0, "sg_arg": 45.0, "sg_putt": 45.0}
OTIS_COL = {"sg_ott": "sg_off_the_tee", "sg_app": "sg_approach", "sg_arg": "sg_around_green",
            "sg_putt": "sg_putting"}
K_SD = 40.0


def rsc_payload(html):
    ch = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S)
    return "".join(json.loads('"' + c + '"') for c in ch)


def grab_array(s, key):
    j = s.find('"%s":[' % key)
    if j < 0:
        return None
    i = j + len(key) + 3
    depth = 0
    for k in range(i, len(s)):
        if s[k] == "[":
            depth += 1
        elif s[k] == "]":
            depth -= 1
            if depth == 0:
                return json.loads(s[i:k + 1])
    return None


def parse_page(html):
    s = rsc_payload(html)
    title = re.search(r"<title>([^<]+?) \u2014", html) or re.search(r"<title>([^<]+?) —", html)
    ids = re.findall(r'"player_id":"?(\d+)"?', s)
    return {"name": title.group(1).strip() if title else None,
            "player_ids": sorted(set(ids)),
            "seasons": grab_array(s, "seasons") or [],
            "results": grab_array(s, "recent_results") or []}


def fnum(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def skill(seasons, k):
    out, n_out = {}, {}
    for c, col in OTIS_COL.items():
        num = den = 0.0
        for row in seasons:
            w = SEASON_W.get(row.get("season"))
            v, n = fnum(row.get(col)), fnum(row.get("measured_rounds"))
            if w and v is not None and n:
                num += w * n * v
                den += w * n
        if den == 0:
            out[c], n_out[c] = None, 0.0
        else:
            out[c] = (num / den) * den / (den + k[c])
            n_out[c] = den
    return out, n_out


def skill_from_snapshot_row(row, raw_dir, k):
    """Recompute one player's SG components from the archived raw page with a different k."""
    b = open(os.path.join(raw_dir, row["otis_slug"] + ".html"), "rb").read()
    if hashlib.sha256(b).hexdigest() != row["page_sha256"]:
        raise ValueError("RAW_PAGE_HASH_MISMATCH")
    sg, _ = skill(parse_page(b.decode("utf-8"))["seasons"], k)
    return sg


def within_event_ss(results):
    ss, df, n_ev = 0.0, 0, 0
    for r in results:
        if r.get("format") != "stroke":
            continue
        sc = [fnum(r.get("r%d" % i)) for i in range(1, 5)]
        sc = [x for x in sc if x is not None and 55 <= x <= 95]
        if len(sc) >= 2:
            m = sum(sc) / len(sc)
            ss += sum((x - m) ** 2 for x in sc)
            df += len(sc) - 1
            n_ev += 1
    return ss, df, n_ev


def recent_form(results, n=8):
    vals = []
    for r in results:
        sg = r.get("sg") if isinstance(r.get("sg"), dict) else None
        if r.get("format") == "stroke" and sg and fnum(sg.get("total")) is not None:
            vals.append((r["start_date"], float(sg["total"]), int(sg.get("rounds") or 0)))
        if len(vals) == n:
            break
    tot_r = sum(v[2] for v in vals)
    return {"events": len(vals), "rounds": tot_r,
            "sg_total_per_round": (sum(v[1] * v[2] for v in vals) / tot_r) if tot_r else None,
            "last_start": vals[0][0] if vals else None}


def build(raw_dir, captured_utc, k=K_BASE):
    rows, pages, ss_pool, df_pool = [], {}, 0.0, 0
    for tee, slug, pid, name in F.FIELD:
        path = os.path.join(raw_dir, slug + ".html")
        b = open(path, "rb").read()
        pg = parse_page(b.decode("utf-8"))
        pages[slug] = (pg, hashlib.sha256(b).hexdigest())
        ss, df, _ = within_event_ss(pg["results"])
        ss_pool += ss
        df_pool += df
    pooled_var = ss_pool / df_pool
    for tee, slug, pid, name in F.FIELD:
        pg, sha = pages[slug]
        sg, n = skill(pg["seasons"], k)
        ss, df, nev = within_event_ss(pg["results"])
        sd = math.sqrt((ss + K_SD * pooled_var) / (df + K_SD))
        identity_ok = pg["name"] == name and pg["player_ids"] == [pid]
        row = {"player_id": "pgatour:" + pid, "name": name, "otis_slug": slug,
               "tee_time_r1_utc": tee, "identity_verified": bool(identity_ok),
               "page_sha256": sha, **sg, "n_rounds": n,
               "round_sd": round(sd, 4) if any(v is not None for v in sg.values()) else None,
               "round_sd_df": df, "round_sd_events": nev,
               "recent_form": recent_form(pg["results"])}
        rows.append(row)
    manifest = "".join(sorted(pages[s][1] for s in pages)).encode()
    snap = {"provider": "otisgolf.com (restating PGA TOUR ShotLink season SG)",
            "event_id": F.EVENT_ID, "captured_utc": captured_utc,
            "event_start_utc": F.FIRST_TEE_UTC, "source_sha256": hashlib.sha256(manifest).hexdigest(),
            "pooled_within_event_sd": round(math.sqrt(pooled_var), 4),
            "construction": {"season_w": SEASON_W, "k": k, "k_sd": K_SD}, "players": rows}
    return snap, manifest


if __name__ == "__main__":
    raw_dir, cap, out = sys.argv[1], sys.argv[2], sys.argv[3]
    snap, manifest = build(raw_dir, cap)
    from models.pga.snapshot_gate import validate_snapshot
    gate = validate_snapshot(snap, manifest, provider_verified=False)
    snap["gate_result_provider_verified_false"] = gate
    per_player = {}
    for p in snap["players"]:
        g = validate_snapshot({**snap, "players": [p, snap["players"][0] if p is not snap["players"][0] else snap["players"][1]]}, manifest, provider_verified=True)
        per_player[p["name"]] = g["status"] if g["status"] != "BLOCKED" else g["reasons"]
    snap["gate_per_player_if_provider_attested"] = per_player
    json.dump(snap, open(out, "w"), indent=1, sort_keys=True)
    print(json.dumps(gate)[:400])
    print(json.dumps(per_player, indent=0))
