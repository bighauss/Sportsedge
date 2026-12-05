import json, math, os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
import empirical_ratio_pricer as P  # noqa: E402


def _train(seed=1, n=3000):
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        f = rng.uniform(30, 90)
        rows.append((f, float(round(f * rng.gammavariate(2.0, 0.5)))))  # right-skewed, mean ratio 1
    return {"rec_yds": rows}


def test_probabilities_sum_to_one_and_half_line_has_no_push():
    t = P.fit_table(_train(), train_seasons=[2018])
    r = P.price(t, "rec_yds", 60.0, 55.5)
    assert r["flag"] == "OK" and r["p_push"] == 0.0
    assert abs(r["p_over"] + r["p_push"] + r["p_under"] - 1) < 1e-12


def test_whole_line_has_push_mass():
    t = P.fit_table(_train())
    r = P.price(t, "rec_yds", 60.0, 55)
    assert 0 < r["p_push"] < 0.1
    assert abs(r["p_over"] + r["p_push"] + r["p_under"] - 1) < 1e-12


def test_right_skew_median_below_mean_so_over_at_forecast_below_half():
    # symmetric normal would give 0.5 at line == f; skewed truth must give less
    t = P.fit_table(_train())
    assert P.price(t, "rec_yds", 60.0, 59.5)["p_over"] < 0.47


def test_monotone_in_line():
    t = P.fit_table(_train())
    ps = [P.price(t, "rec_yds", 60.0, L + 0.5)["p_over"] for L in range(10, 150, 5)]
    assert all(a >= b for a, b in zip(ps, ps[1:]))


def test_out_of_bin_forecast_is_priced_and_flagged_not_dropped():
    t = P.fit_table(_train())  # only 25-50 and 50-100 bins populated
    r = P.price(t, "rec_yds", 300.0, 250.5)
    assert r["flag"] == "EXTRAPOLATED_BIN" and r["p_over"] is not None
    r = P.price(t, "rec_yds", 5.0, 4.5)
    assert r["flag"] == "EXTRAPOLATED_BIN" and r["p_over"] is not None


def test_unknown_stat_and_bad_input_refuse():
    t = P.fit_table(_train())
    assert P.price(t, "rush_yds", 50, 49.5)["flag"] == "NO_TABLE"
    assert P.price(t, "rec_yds", 0, 9.5)["flag"] == "BAD_INPUT"
    assert P.price(t, "rec_yds", 50, float("nan"))["flag"] == "BAD_INPUT"


def test_table_is_serialisable_and_hash_stable():
    t = P.fit_table(_train())
    t2 = json.loads(json.dumps(t))
    assert P.table_sha256(t) == P.table_sha256(t2)
    assert t["sport"] == "NFL"
    assert P.price(t2, "rec_yds", 60.0, 55.5) == P.price(t, "rec_yds", 60.0, 55.5)


def test_committed_holdout_report_is_nfl_train_only_with_pinned_table_hash():
    here = os.path.dirname(__file__)
    rep = json.load(open(os.path.join(here, "nfl_prop_empirical_ratio_holdout_2023_2025.json")))
    assert rep["train_seasons"] == [2018, 2019, 2020, 2021, 2022]
    assert not set(rep["train_seasons"]) & set(rep["holdout_seasons"])
    assert len(rep["table_sha256"]) == 64
    for st, v in rep["stats"].items():
        # full coverage: every proxy line priced, none dropped
        assert v["pricer"]["n"] == v["proxy_lines"] == sum(v["flags"].values())


def _rec_train(seed=3, n=6000):
    # Low-volume receivers are relatively MORE dispersed than high-volume ones (count data).
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        f = rng.uniform(0.5, 9.0)
        lam = f * rng.gammavariate(4.0 if f > 4.5 else 1.0, 0.25 if f > 4.5 else 1.0)
        # Poisson draw by inversion
        k, p, u = 0, math.exp(-lam), rng.random()
        c = p
        while u > c:
            k += 1; p *= lam / k; c += p
        rows.append((f, float(k)))
    return {"receptions": rows}


def test_receptions_get_count_scale_bins_not_one_yards_bin():
    t = P.fit_table(_rec_train())
    bins = t["stats"]["receptions"]
    assert len(bins) >= 4, bins.keys()  # v1 put every receptions forecast in bin [0, 10)
    lo_bin = P.price(t, "receptions", 2.0, 1.5)["bin"]
    hi_bin = P.price(t, "receptions", 7.0, 6.5)["bin"]
    assert lo_bin != hi_bin


def test_yards_edges_unchanged_and_serialised_per_stat():
    t = P.fit_table({**_train(), **_rec_train()})
    assert t["edges_by_stat"]["rec_yds"] == [0, 10, 25, 50, 100, 200, "inf"]
    assert t["edges_by_stat"]["receptions"] == [0, 2.5, 3.5, 4.5, 6, "inf"]
    rt = json.loads(json.dumps(t))
    assert P.price(rt, "receptions", 7.0, 6.5) == P.price(t, "receptions", 7.0, 6.5)


def test_v1_table_shape_still_prices():
    t = P.fit_table(_train(), edges=P.EDGES)
    v1 = {k: v for k, v in t.items() if k != "edges_by_stat"}
    v1["edges"] = [0, 10, 25, 50, 100, 200, "inf"]
    assert P.price(v1, "rec_yds", 60.0, 55.5) == P.price(t, "rec_yds", 60.0, 55.5)


def test_explicit_edges_override_per_stat_default():
    t = P.fit_table(_rec_train(), edges=P.EDGES)
    assert list(t["stats"]["receptions"]) == ["0"]
