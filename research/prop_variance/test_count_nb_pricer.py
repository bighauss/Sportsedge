import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import count_nb_pricer as nb  # noqa: E402


def _poisson_pmf(mu, k):
    return math.exp(-mu) * mu ** k / math.factorial(k)


def test_poisson_fallback_matches_closed_form():
    below, at = nb.nb_cdf_pmf(3.2, None, 4)
    assert abs(at - _poisson_pmf(3.2, 4)) < 1e-12
    assert abs(below - sum(_poisson_pmf(3.2, j) for j in range(4))) < 1e-12


def test_nb_pmf_sums_to_one_and_has_right_mean():
    mu, size = 4.0, 5.0
    tot, mean, p_prev = 0.0, 0.0, None
    for k in range(200):
        _, p = nb.nb_cdf_pmf(mu, size, k)
        tot += p
        mean += k * p
    assert abs(tot - 1) < 1e-9 and abs(mean - mu) < 1e-6


def _table():
    rnd = random.Random(1)
    rows = []
    for _ in range(4000):
        f = rnd.uniform(1, 9)
        # NB(mean=f, size=4) as Poisson-gamma mixture
        lam = rnd.gammavariate(4.0, f / 4.0)
        y, t, L = 0, 1.0, math.exp(-lam)
        while True:
            t *= rnd.random()
            if t <= L:
                break
            y += 1
        rows.append((f, y))
    return nb.fit_nb_table({"receptions": rows}, train_seasons=[2018])


def test_mom_recovers_overdispersion_on_synthetic():
    t = _table()
    for b in t["stats"]["receptions"].values():
        assert 0.85 < b["a"] < 1.15
        assert b["size"] is not None and 1.5 < b["size"] < 12


def test_whole_line_probabilities_sum_to_one_and_half_line_has_no_push():
    t = _table()
    w = nb.price(t, "receptions", 4.0, 4)
    assert abs(w["p_over"] + w["p_push"] + w["p_under"] - 1) < 1e-9 and w["p_push"] > 0
    h = nb.price(t, "receptions", 4.0, 4.5)
    assert h["p_push"] == 0.0
    # half line 4.5 over == whole line 4 over (Y >= 5)
    assert abs(h["p_over"] - w["p_over"]) < 1e-12


def test_coverage_flags_never_drop():
    t = _table()
    del t["stats"]["receptions"]["0"]  # no fitted bin for f < 2.5
    r = nb.price(t, "receptions", 1.0, 0.5)
    assert r["flag"] == "EXTRAPOLATED_BIN" and r["bin"] == 1 and r["p_over"] is not None
    assert nb.price(t, "rec_yds", 50.0, 40.5)["flag"] == "NO_TABLE"
    assert nb.price(t, "receptions", 0.0, 3.5)["flag"] == "BAD_INPUT"


def test_underdispersed_bin_falls_back_to_poisson_and_is_flagged():
    rows = [(3.0, 3)] * 300  # zero variance
    t = nb.fit_nb_table({"receptions": rows})
    b = next(iter(t["stats"]["receptions"].values()))
    assert b["size"] is None
    assert nb.price(t, "receptions", 3.0, 2.5)["flag"] == "POISSON_FALLBACK"


def test_nfl_only_schema():
    t = _table()
    assert t["sport"] == "NFL" and t["status"] == "PAPER_RESEARCH_ONLY"
