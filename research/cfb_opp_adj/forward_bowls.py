"""OA-1 forward bowl projections, frozen before kickoff (PREREG_oa1_forward_bowls.md). PAPER / 0u.

Fits OA-1 (screen.py model B, same constants) on every completed game in the saved CFBD files that started
before --freeze-utc, then projects every not-yet-played FBS-vs-FBS postseason game. No network.
  python research/cfb_opp_adj/forward_bowls.py GAMES_DIR POSTSEASON_JSON --freeze-utc 2026-12-26T17:00:00Z --out P.json
GAMES_DIR holds games_2024.json, games_2025.json, games_2026.json (CFBD /games, regular season).
"""
import argparse, hashlib, json, sys
from datetime import datetime
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "common"))
import owner_price_scope as OS  # noqa: E402

HL, RIDGE = 120.0, 8.0                     # identical to screen.py (OA-1)


def day(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() / 86400


def games(rows, y):
    out = []
    for g in rows:
        hc, ac = g.get("homeClassification"), g.get("awayClassification")
        if "fbs" not in (hc, ac):
            continue
        tid = lambda i, c: i if c == "fbs" else "FCS"
        out.append(dict(y=y, t=day(g["startDate"]), h=tid(g["homeId"], hc), a=tid(g["awayId"], ac), id=g["id"],
                        hp=g.get("homePoints"), ap=g.get("awayPoints"), done=bool(g.get("completed")),
                        n=bool(g["neutralSite"]), fbs=(hc == ac == "fbs"), home=g["homeTeam"], away=g["awayTeam"],
                        start=g["startDate"]))
    return out


def fit(train, t0):
    w = np.array([0.5 ** ((t0 - g["t"]) / HL) for g in train])
    teams = sorted({g["h"] for g in train} | {g["a"] for g in train}, key=str); ix = {k: i for i, k in enumerate(teams)}
    T = len(teams); mu = np.average([(g["hp"] + g["ap"]) / 2 for g in train], weights=w)
    rows, ys, ws = [], [], []
    for g, wi in zip(train, w):
        for o, d, p, home in ((g["h"], g["a"], g["hp"], 0 if g["n"] else 1), (g["a"], g["h"], g["ap"], 0)):
            x = np.zeros(2 * T + 1); x[ix[o]] = 1; x[T + ix[d]] = 1; x[2 * T] = home
            rows.append(x); ys.append(p - mu); ws.append(wi)
    X, Y, W = np.array(rows), np.array(ys), np.array(ws)
    P = np.eye(2 * T + 1) * RIDGE; P[2 * T, 2 * T] = 1e-6
    b = np.linalg.solve(X.T @ (X * W[:, None]) + P, X.T @ (W * Y))
    return ix, b[:T], b[T:2 * T], b[2 * T], mu


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("games_dir"); ap.add_argument("postseason")
    ap.add_argument("--freeze-utc", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = day(a.freeze_utc)
    files, G = {}, []
    for y in (2024, 2025, 2026):
        path = f"{a.games_dir}/games_{y}.json"; raw = open(path, "rb").read(); files[path] = hashlib.sha256(raw).hexdigest()
        G += [g for g in games(json.loads(raw), y)]
    raw = open(a.postseason, "rb").read(); files[a.postseason] = hashlib.sha256(raw).hexdigest()
    post = games(json.loads(raw), 2026)
    ids = {g["id"] for g in post}
    G = [g for g in G if g["id"] not in ids] + post          # the fresher postseason file wins
    train = [g for g in G if g["done"] and g["hp"] is not None and g["ap"] is not None and g["t"] < t0]
    ix, off, de, hfa, mu = fit(train, t0)
    proj, skipped = [], []
    for g in sorted(post, key=lambda g: g["t"]):
        if not g["fbs"] or g["done"]:
            continue
        if g["t"] <= t0:
            skipped.append([g["id"], "kickoff not after freeze"]); continue
        if g["h"] not in ix or g["a"] not in ix:
            skipped.append([g["id"], "team not in training"]); continue
        i, j = ix[g["h"]], ix[g["a"]]
        m = (off[i] + de[j]) - (off[j] + de[i]) + (0 if g["n"] else hfa)
        tot = 2 * mu + off[i] + de[j] + off[j] + de[i] + (0 if g["n"] else hfa)   # HFA adds to home points
        proj.append(dict(cfbd_id=g["id"], start_utc=g["start"], home=g["home"], away=g["away"], neutral=g["n"],
                         owner_excluded=any(OS.excluded(t) for t in (g["home"], g["away"])),
                         oa1_home_margin=round(float(m), 3), oa1_total=round(float(tot), 3)))
    doc = dict(schema="sportsedge-oa1-forward-bowls-v1", freeze_utc=a.freeze_utc, train_games=len(train),
               latest_train_start=max(g["start"] for g in train), hfa=round(float(hfa), 3), inputs_sha256=files,
               constants=dict(half_life_days=HL, ridge=RIDGE), projections=proj, skipped=skipped,
               note="PAPER / 0u. Model margins only; no prices. Frozen before kickoff of every listed game.")
    body = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    open(a.out, "w").write(body)
    print(json.dumps(dict(projected=len(proj), skipped=len(skipped), train=len(train),
                          sha256=hashlib.sha256(body.encode()).hexdigest())))


if __name__ == "__main__":
    sys.exit(main())
