"""Risk Lock option B proof: #630 engine (blob 40a0559) vs restored frozen engine (8bbe83b) + display wrapper.

python3 research/cbb_option_b/prove_bit_identity.py [N_SLATES]
Loads the #630 blob from git history (needs full history), builds N random synthetic slates (seed 20261203) by
perturbing test_cbb's fixture teams/odds/props, and asserts for every slate:
  * every projection, probability, price, EV, selection and ordering is identical (exact float equality),
  * every numeric column of cbb_card.csv is identical to #630's,
  * only display differs: stars/flames from the documented thresholds, no per-play validation/status labels.
"""
import csv, hashlib, importlib.util, json, os, random, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "models", "cbb"))
NUM = ("type", "game_id", "bet", "side", "line", "price", "proj", "model_p", "market_p", "blend_p", "raw_ev", "blend_ev")
CSVNUM = ("type", "bet", "price", "proj", "model_p", "market_p", "blend_p", "raw_ev", "blend_ev")
BLOB_630, BLOB_FROZEN = "40a05593e621965b2ac3b2cbcecbf771933d35a5", "8bbe83b7a17d184b3521094b40e00be66ba0f852"


def load_blob(blob, name, tmp):
    p = os.path.join(tmp, name + ".py")
    open(p, "wb").write(subprocess.run(["git", "cat-file", "blob", blob], cwd=ROOT, capture_output=True, check=True).stdout)
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def perturb(inputs, rng):
    for k in ("teams", "odds", "props"):
        rows = list(csv.DictReader(open(inputs[k])))
        for r in rows:
            if k == "teams":
                for c in ("adjoe", "adjde", "adj_t"):
                    r[c] = round(float(r[c]) + rng.uniform(-6, 6), 2)
            elif k == "odds":
                if r["line"] not in ("", None):
                    r["line"] = float(r["line"]) + rng.choice((-3, -1.5, -0.5, 0, 0.5, 1.5, 3)) * (1 if r["side"] in ("home", "over") else (-1 if r["market"] == "spread" else 1))
                r["price_american"] = rng.choice((-130, -120, -115, -110, -105, 100, 105, 110)) if r["market"] != "ml" else r["price_american"]
                r["opp_price_american"] = rng.choice((-130, -120, -115, -110, -105, 100, 105)) if r["market"] != "ml" else r["opp_price_american"]
            else:
                r["line"] = float(r["line"]) + rng.choice((-2, -1, 0, 1, 2))
                r["over_price"] = rng.choice((-125, -115, -110, -105, 100)); r["under_price"] = rng.choice((-125, -115, -110, -105, 100))
        with open(inputs[k], "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)


def main(n=300):
    import test_cbb as T
    import cbb_card_display as W
    assert subprocess.run(["git", "hash-object", os.path.join(ROOT, "models/cbb/sportsedge_cbb_model.py")], capture_output=True, text=True).stdout.strip() == BLOB_FROZEN
    rng = random.Random(20261203)
    tmp = tempfile.mkdtemp()
    m630 = load_blob(BLOB_630, "m630", tmp)
    stats = dict(slates=0, rows=0, dropped=0, csv_numeric_identical=0)
    for _ in range(n):
        T.SAMPLES = tempfile.mkdtemp(); inputs = T.make_samples(); perturb(inputs, rng)
        a, b = tempfile.mkdtemp(), tempfile.mkdtemp()
        ra, rb = m630.run_card(inputs, out_dir=a), W.run_card(inputs, out_dir=b)
        num = lambda R: [{k: r.get(k) for k in NUM} for r in R]
        assert num(ra["rows"]) == num(rb["rows"]) and ra["projections"] == rb["projections"] and ra["dropped"] == rb["dropped"] and ra["stacks"] == rb["stacks"]
        ca = [{k: r[k] for k in CSVNUM} for r in csv.DictReader(open(os.path.join(a, "cbb_card.csv")))]
        cb = [{k: r[k] for k in CSVNUM} for r in csv.DictReader(open(os.path.join(b, "cbb_card.csv")))]
        assert ca == cb
        assert all(r["stars"] == W.display_stars(r["blend_ev"]) and r["flame"] == (r["stars"] >= 4) and "status" not in r for r in rb["rows"])
        stats["slates"] += 1; stats["rows"] += len(ra["rows"]); stats["dropped"] += len(ra["dropped"])
        stats["csv_numeric_identical"] += 1
    print(json.dumps(dict(stats, blob_630=BLOB_630, blob_frozen=BLOB_FROZEN, verdict="BIT_IDENTICAL"), indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
