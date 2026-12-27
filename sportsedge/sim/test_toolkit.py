"""Each function against a known answer or simulated truth."""
import math

import numpy as np
import pytest

from sportsedge.sim import toolkit as T
from sportsedge.sim.evaluate import ablate, benjamini_hochberg


def rng(s=0):
    return np.random.default_rng(s)


def test_needed_draws_gives_the_standard_error_asked_for():
    n = T.needed_draws(.5, .005)
    assert n == 10_000
    est = rng().binomial(n, .5, 4000) / n
    assert est.std() == pytest.approx(.005, rel=.05)
    with pytest.raises(ValueError):
        T.needed_draws(1, .01)


def test_split_half_and_seed_stability_catch_dependent_draws():
    z = [T.split_half(rng(s).random(2000) < .4)["z"] for s in range(400)]
    assert np.std(z) == pytest.approx(1, abs=.12)
    assert abs(T.split_half(np.r_[np.zeros(500), np.ones(500)])["z"]) > 3
    good = [T.seed_stability(rng(s).binomial(1000, .3, 20) / 1000, math.sqrt(.21 / 1000))["p_value"] for s in range(400)]
    assert np.mean(np.array(good) < .05) == pytest.approx(.05, abs=.03)
    # each draw copied four times: the claimed error is half the real one
    assert T.seed_stability(rng(1).binomial(250, .3, 20) / 250, math.sqrt(.21 / 1000))["p_value"] < .01


def test_effective_n_known_answers():
    g = np.repeat(np.arange(200), 5)
    same = T.effective_n(np.repeat(rng().normal(size=200), 5), g)
    assert same["n_eff"] == pytest.approx(200, rel=.02)                      # five copies are one row
    rho = .25                                                                  # design effect 1 + 4 * rho = 2
    x = [T.effective_n(math.sqrt(rho) * np.repeat(rng(s).normal(size=200), 5)
                       + math.sqrt(1 - rho) * rng(900 + s).normal(size=1000), g)["design_effect"] for s in range(100)]
    assert np.mean(x) == pytest.approx(2, abs=.1)
    assert T.effective_n([1., 2., 3.], [1, 1, 2])["state"] == "INSUFFICIENT_BLOCKS"


def test_crps_matches_the_normal_closed_form():
    s = rng().normal(3, 2, 200_000)
    z = (4 - 3) / 2
    exact = 2 * (z * (2 * T._phi(z) - 1) + 2 * math.exp(-z * z / 2) / math.sqrt(2 * math.pi) - 1 / math.sqrt(math.pi))
    assert T.crps(s, 4) == pytest.approx(exact, abs=.01)
    assert T.crps([5, 5, 5], 7) == 2


def test_pit_is_uniform_when_right_and_flags_wrong_width():
    r = rng(2)

    def run(sd):
        v = [T.pit(r.poisson(3, 400) if sd is None else r.normal(0, sd, 400), r.poisson(3) if sd is None else r.normal(), r.random())
             for _ in range(1500)]
        return v, T.pit_check(v, list(range(1500)), reps=300)
    v, ok = run(None)                                                          # discrete counts, heavy ties
    assert abs(np.mean(v) - .5) < .03 and ok["verdict"] == "NO_SPREAD_PROBLEM_FOUND"
    assert ok["tails"][0]["high"]["mean"] == pytest.approx(.05, abs=.02)
    assert run(.6)[1]["verdict"] == "DRAWS_TOO_NARROW" and run(1.7)[1]["verdict"] == "DRAWS_TOO_WIDE"


def test_calibration_line_recovers_the_truth_and_curve_intervals_cover():
    r = rng(3)
    q = r.uniform(.05, .95, 40_000)
    won = r.random(40_000) < q
    logit = np.log(q / (1 - q))
    over = 1 / (1 + np.exp(-2 * logit))                                        # twice too extreme -> slope one half
    a, b = T.calibration_line(over, won)
    assert b == pytest.approx(.5, abs=.02) and a == pytest.approx(0, abs=.03)
    cover = [c["gap_ci95"][0] <= 0 <= c["gap_ci95"][1] for c in
             T.calibration_curve(q[:8000], won[:8000], list(np.arange(8000) // 4), bins=20, reps=300)]
    assert np.mean(cover) >= .8


def test_shrink_normal_recovers_spread_and_beats_raw_means():
    r, gaps, cov = rng(4), [], []
    for _ in range(30):
        true = r.normal(5, 2, 200)
        v = r.uniform(1, 9, 200)
        obs = r.normal(true, np.sqrt(v))
        post, sd, prior = T.shrink_normal(obs, v)
        gaps.append(((post - true) ** 2).mean() / ((obs - true) ** 2).mean())
        cov.append((abs(post - true) < 1.96 * sd).mean())
    assert max(gaps) < .75 and np.mean(cov) == pytest.approx(.95, abs=.015)
    assert prior["all"]["between_sd"] == pytest.approx(2, abs=.5)
    post, _, p = T.shrink_normal([1, 1.1, .9, 5, 5.1, 4.9], [9] * 6, ["a"] * 3 + ["b"] * 3)
    assert post[:3] == pytest.approx([1] * 3) and post[3:] == pytest.approx([5] * 3) and p["a"]["between_sd"] == 0


def test_shrink_rate_recovers_beta_prior():
    r = rng(5)
    n = r.integers(10, 200, 4000)
    p = r.beta(6, 14, 4000)                                                    # mean .3, strength 20
    k = r.binomial(n, p)
    post, mu, strength = T.shrink_rate(k, n)
    assert mu == pytest.approx(.3, abs=.01) and strength == pytest.approx(20, rel=.1)
    assert ((post - p) ** 2).mean() < ((k / n - p) ** 2).mean()
    assert T.shrink_rate([1, 1, 1], [2, 2, 2])[2] == math.inf


def test_cusum_false_alarm_rate_and_detection():
    r = rng(6)
    draw = lambda *s: r.standard_t(5, s) * 10                                  # heavy tails, not normal
    h = T.cusum_threshold(draw(400), 100, false_alarm=.05, reps=3000)
    false = np.mean([T.cusum(draw(400), draw(100), h)["alarm"] for _ in range(1500)])
    assert .02 < false < .09
    hit = [T.cusum(draw(400), draw(100) + 10, h) for _ in range(200)]
    assert np.mean([x["alarm"] for x in hit]) > .95 and np.mean([x["direction"] == "UP" for x in hit if x["alarm"]]) > .95


def test_correlation_check():
    r = rng(7)
    x = r.normal(size=600)
    y = .5 * x + math.sqrt(.75) * r.normal(size=600)
    assert T.correlation_check([.45, .5], x, y)["verdict"] == "CONSISTENT"
    assert T.correlation_check(0., x, y)["verdict"] == "SIMULATED_TOO_LOW"


def test_attribution_adds_up_and_finds_a_fake_edge():
    r = rng(8)
    rows = [{"p": .6, "p_dk": .5, "dec": 1.909, "won": bool(r.random() < .5), "g": i // 2, "m": "x" if i % 2 else "y"}
            for i in range(4000)]
    a = T.attribute(rows, block="g", reps=300)["all"]
    assert a["roi"]["mean"] == pytest.approx(sum(a[k]["mean"] for k in ("vig", "claimed", "surprise")))
    assert a["claimed"]["mean"] == pytest.approx(.1909) and a["vig"]["mean"] == pytest.approx(-.0455)
    lo, hi = a["realised_vs_market"]["ci95"]
    assert lo < 0 < hi                                                          # claimed 19%, realised nothing
    assert set(T.attribute(rows, block="g", by="m", reps=50)) == {"x", "y"}


def test_drawdown():
    d = T.drawdown([1, 1, -1, -1, -1, 2])
    assert (d["max_drawdown"], d["peak_index"], d["trough_index"], d["final"]) == (3, 2, 5, 1)
    assert T.drawdown([-1, -1])["max_drawdown"] == 2 and T.drawdown([1, 1])["max_drawdown"] == 0


def test_benjamini_hochberg_textbook_and_rate():
    assert benjamini_hochberg([.01, .04, .03, .005]) == pytest.approx([.02, .04, .04, .02])
    assert benjamini_hochberg([.5], dependent=True) == [.5]
    r, fdp = rng(9), []
    for _ in range(400):
        z = np.r_[r.normal(3, 1, 20), r.normal(0, 1, 80)]
        rej = np.array(benjamini_hochberg([1 - T._phi(x) for x in z])) <= .1
        fdp.append(rej[20:].sum() / max(rej.sum(), 1))
    assert np.mean(fdp) == pytest.approx(.08, abs=.02)                         # 0.1 x share of true nulls


def test_ablation_keeps_the_real_feature():
    r = rng(10)
    rows = []
    for i in range(3000):
        a, b = r.normal(size=2)
        rows.append({"a": a, "b": b, "won": bool(r.random() < 1 / (1 + math.exp(-a))), "g": i // 3, "pts": 2 * a})
    out = ablate(rows, {"real": ["a"], "noise": ["b"]}, lambda rs, f: [1 / (1 + math.exp(-x["a"])) if "a" in f else .5 for x in rs],
                 block="g", reps=200)
    assert [g["group"] for g in out["groups"]] == ["real", "noise"]
    assert out["groups"][0]["change"]["ci95"][0] > 0 and out["groups"][1]["change"]["mean"] == 0
    num = ablate(rows, {"real": ["a"]}, lambda rs, f: [2 * x["a"] if f else 0. for x in rs], block="g", target="pts", reps=50)
    assert num["full"] == 0 and num["groups"][0]["change"]["mean"] > 1
