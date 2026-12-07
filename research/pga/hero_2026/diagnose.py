"""Normalize Muse's Hero 2026 captures and run a GATED diagnostic.

Default: provider NOT attested -> diagnostic table only (no selections, no EV counted).
Re-run with --provider-verified (owner attestation of the OTIS source) to also emit price_card rows.
Sportsbook name is NOT a column in the captures; "DraftKings" comes from the owner's description.
"""
import argparse, csv, hashlib, json, os, re, sys
from research.pga.hero_2026.price_card import price, dec

MK = {"Outright": "outright", "Top 5": "top5", "Top 10": "top10", "Matchup": "matchup"}
SLOTS = {"outright": 1, "top5": 5, "top10": 10}


def normalize(path, comment_url):
    out, bad = [], []
    for n, r in enumerate(csv.DictReader(open(path)), 2):
        prov = {"src_file": os.path.basename(path), "src_line": n, "comment_url": comment_url}
        mk = MK.get(r["market"])
        t = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d) CT$", r["capture_time_ct"] or "")
        if not mk or not t:
            bad.append({**prov, "row": r, "why": "UNPARSEABLE_MARKET_OR_TIME"}); continue
        for side, col in (("over", "over_price"), ("under", "under_price")):
            if r[col] == "":
                continue
            try:
                dec(r[col])
            except (ValueError, TypeError):
                bad.append({**prov, "row": r, "why": "INVALID_ODDS_" + col}); continue
            if mk == "matchup":
                a, b = r["player"].split(" vs ")
                p, o = (a, b) if side == "over" else (b, a)
                out.append({"player": p, "market": mk, "odds_american": r[col], "opponent": o,
                            "tie_offered": "", "captured_utc": "", "capture_time_ct": r["capture_time_ct"],
                            "source": "capture_csv(sportsbook not named in file)", **prov})
            else:
                out.append({"player": r["player"], "market": mk, "odds_american": r[col], "opponent": "",
                            "tie_offered": "", "captured_utc": "", "capture_time_ct": r["capture_time_ct"],
                            "source": "capture_csv(sportsbook not named in file)", "side": side, **prov})
    return out, bad


def novig(rows):
    """Proportional de-vig across the field (sum of implied -> slots). Single-sided Top-N has an
    unknown vig split, so this is approximate; labelled as such."""
    res = {}
    for mk, k in SLOTS.items():
        rs = [r for r in rows if r["market"] == mk]
        s = sum(1 / dec(r["odds_american"]) for r in rs)
        for r in rs:
            res[(r["player"], mk)] = (1 / dec(r["odds_american"])) * k / s, s / k
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pred"); ap.add_argument("close_csv"); ap.add_argument("open_csv"); ap.add_argument("outdir")
    ap.add_argument("--provider-verified", action="store_true")
    ap.add_argument("--close-url", default=""); ap.add_argument("--open-url", default="")
    a = ap.parse_args()
    pred = json.load(open(a.pred)); card = {r["name"]: r for r in pred["card"]}
    os.makedirs(a.outdir, exist_ok=True)
    report = {"mode": "PRICED_PROVIDER_ATTESTED" if a.provider_verified else "DIAGNOSTIC_ONLY_BLOCKED",
              "gate": pred["gate"], "status": "PAPER_0U_NON_COUNTED", "files": {}}
    for tag, path, url in (("close", a.close_csv, a.close_url), ("open", a.open_csv, a.open_url)):
        rows, bad = normalize(path, url)
        nv = novig(rows)
        diag = []
        for r in rows:
            if r["market"] == "matchup":
                diag.append({**r, "status": "REJECTED", "reasons": ["MATCHUP_REJECTED_FAMILY_RULED_2026-11-19"]}); continue
            reasons = ["GATE_BLOCKED_PROVIDER_NOT_ATTESTED"] if not a.provider_verified else []
            if "Tiger Woods" == r["player"]:
                reasons.append("WOODS_NO_SKILL_DATA")
            m = card[r["player"]][r["market"] if r["market"] != "outright" else "win"]
            q, overround = nv[(r["player"], r["market"])]
            d = dec(r["odds_american"])
            edge = m["p"] - q
            if abs(m["p"] - q) / q > 0.5 or abs(edge) > 0.10:
                reasons.append("EXTREME_DISAGREEMENT_PRESUME_MODEL_ERROR")
            diag.append({**r, "model_p": m["p"], "model_p_sens_min": m["sens_min"], "model_p_sens_max": m["sens_max"],
                         "mc_se": m["mc_se"], "break_even": round(1 / d, 5), "novig_market_p_approx": round(q, 5),
                         "field_overround": round(overround, 4), "edge_vs_novig": round(edge, 5),
                         "naive_ev_DIAGNOSTIC": round(m["p"] * d - 1, 4), "status": "DIAGNOSTIC_ONLY", "reasons": reasons})
        report["files"][tag] = {"rows_in": len(rows), "unparseable": bad, "diagnostic": diag}
        if a.provider_verified:
            report["files"][tag]["price_card"] = price(pred, [{k: r[k] for k in ("player", "market", "odds_american", "opponent", "tie_offered", "captured_utc", "source")} for r in rows if r["market"] != "matchup"])
    blob = json.dumps(report, indent=1, sort_keys=True).encode()
    fn = os.path.join(a.outdir, "hero2026_diagnostic_%s.json" % report["mode"])
    open(fn, "wb").write(blob)
    print(fn, hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    main()
