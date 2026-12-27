"""Synthetic seasons with known truth. Nothing here is real golf data."""
import numpy as np
import pandas as pd
import pytest

from research.pga_hole_sim import validate as v
from research.pga_hole_sim.skill import Params, check_rounds, fit, golfers
from research.pga_hole_sim.synthetic import seasons

AS_OF = "2030-01-01"


@pytest.fixture(scope="module")
def data():
    return seasons(mode="normal", n_events=50, n_players=200, field=100, seed=3, drift_sd=0.0)


def test_recovers_known_skill_and_variances(data):
    rounds, events, _, truth = data
    f = fit(rounds, events["event_end"].max() + pd.Timedelta(days=1), Params(half_life=1500., form_sd=0.))
    t = truth.groupby("player_id").last().join(f.skill, rsuffix="_fit")
    err = t["skill_fit"] - t["skill"]
    assert np.corrcoef(t["skill"], t["skill_fit"])[0, 1] > .9
    assert .8 < (err / np.sqrt(t["skill_var"])).std() < 1.25
    assert f.round_sd == pytest.approx(truth["round_sd"].mean(), abs=.12)
    assert f.week_sd == pytest.approx(.6, abs=.25) and f.common_sd == pytest.approx(.8, abs=.2)
    assert f.wave_sd == pytest.approx(.5, abs=.2)


def test_wave_effect_is_not_counted_again_as_a_round_effect():
    """The engine adds common_sd and wave_sd, so the part of a round's shift that waves explain must come out."""
    rounds, *_ = seasons(mode="normal", n_events=80, n_players=200, field=100, seed=8, common_sd=.5, wave_sd=1.5)
    f = fit(rounds, AS_OF.replace("2030", "2022"))
    assert f.wave_sd == pytest.approx(1.5, abs=.25)
    assert f.common_sd < 1.0                            # truth .5 with wide sampling error; 1.51 when counted twice


def test_every_grid_setting_states_honest_skill_uncertainty():
    rounds, events, _, truth = seasons(mode="normal", seed=101)     # skills drift, as in the proof runs
    x = truth.groupby("player_id").last()
    for h in v.GRID["half_life"]:
        for fs in v.GRID["form_sd"]:
            f = fit(rounds, events["event_end"].max() + pd.Timedelta(days=1), Params(half_life=h, form_sd=fs)).skill
            z = (f["skill"] + f["form"] - x["skill"]) / np.sqrt(f["skill_var"] + f["form_var"])
            assert .8 < z.std() < 1.2, (h, fs)


def test_field_strength_is_taken_out():
    """Two equal golfers, one always in strong fields: a raw average misjudges them, the fit does not."""
    rng = np.random.default_rng(0)
    rows = []
    for e in range(60):
        strong = e % 2 == 0
        names = [("S" if strong else "W") + str(i) for i in range(30)] + ["LINK" + str(i) for i in range(20)]
        names += ["hero_strong"] if strong else ["hero_weak"]
        skill = [2.0 if n[0] == "S" else -2.0 if n[0] == "W" else 0.0 for n in names]
        for r in (1, 2):
            s = np.rint(72 - np.array(skill) + rng.normal(0, 2.8, len(names)))
            rows.append(pd.DataFrame({"event_id": f"e{e}", "event_end": pd.Timestamp("2024-01-01") + pd.Timedelta(days=7 * e),
                                      "course_id": "c", "round": r, "player_id": names, "strokes": s.astype(int)}))
    d = pd.concat(rows, ignore_index=True)
    f = fit(d, AS_OF, Params(half_life=5000., max_age=9000., form_sd=0.))
    s = f.skill["skill"]
    gap = d["strokes"] - d.groupby(["event_id", "round"])["strokes"].transform("mean")
    raw = -gap.groupby(d["player_id"]).mean()
    assert raw["hero_weak"] - raw["hero_strong"] > 1.2
    assert abs(s["hero_weak"] - s["hero_strong"]) < .9
    assert s[[f"S{i}" for i in range(30)]].mean() - s[[f"W{i}" for i in range(30)]].mean() > 3


def test_point_in_time_future_rounds_cannot_change_a_fit(data):
    rounds, events, _, _ = data
    ev = events.iloc[30]
    a = fit(rounds, ev["event_start"])
    later = rounds.copy()
    later.loc[later["event_end"] >= ev["event_start"], "strokes"] = 95
    b = fit(later, ev["event_start"])
    pd.testing.assert_frame_equal(a.skill, b.skill)
    assert a.last_event_end < ev["event_start"] and a.course == b.course
    same_day = fit(rounds, ev["event_end"])             # an event ending on as_of is not finished yet
    assert same_day.last_event_end < ev["event_end"]


def test_shrinkage_form_and_course_effects(data):
    rounds, events, _, _ = data
    f = fit(rounds, AS_OF.replace("2030", "2021"))
    few, many = f.skill["n_rounds"] <= 6, f.skill["n_rounds"] >= 40
    assert many.any()
    if few.any():
        assert f.skill.loc[few, "skill_var"].min() > f.skill.loc[many, "skill_var"].max()
    off = fit(rounds, "2021-01-01", Params(form_sd=0., course_sd=0.))
    assert (off.skill["form"] == 0).all() and off.course == {}
    assert max(abs(e) for e, _ in f.course.values()) < .5
    g, unseen = golfers(f, [f.skill.index[0], "nobody"], "c1")
    assert unseen == ["nobody"] and g[1].skill == 0 and g[1].skill_se > g[0].skill_se


def test_recent_form_reacts(data):
    rounds, events, _, _ = data
    hot = rounds.copy()
    pid = hot["player_id"].value_counts().index[0]
    recent = (hot["player_id"] == pid) & (hot["event_end"] > events["event_end"].max() - pd.Timedelta(days=60))
    assert recent.any()
    hot.loc[recent, "strokes"] -= 4
    day = events["event_end"].max() + pd.Timedelta(days=1)
    assert fit(hot, day).skill.loc[pid, "form"] > fit(rounds, day).skill.loc[pid, "form"] + .05


def test_bad_rounds_are_refused(data):
    r = data[0]
    for bad in (r.drop(columns="course_id"), pd.concat([r, r.iloc[:1]]), r.assign(strokes=r["strokes"] + .5),
                r.assign(strokes=30), r.assign(player_id=None), r.assign(round=5),
                r.assign(course_id=[str(i) for i in range(len(r))])):
        with pytest.raises(ValueError):
            check_rounds(bad)
    with pytest.raises(ValueError, match="TOO_FEW"):
        fit(r, "2020-01-10")


def test_actual_event_settles_like_a_simulated_one():
    ev = pd.Series(dict(event_id="e", event_end="2024-01-04", rounds=4, cut_after=2, cut_top=2, cut_within=None))
    sc = {"a": (70, 70, 70, 70), "b": (70, 70, 71, 71), "c": (70, 70, 71, 71), "d": (75, 75), "w": (70,)}
    rounds = pd.DataFrame([(p, i + 1, s) for p, x in sc.items() for i, s in enumerate(x)],
                          columns=["player_id", "round", "strokes"])
    res = pd.DataFrame({"player_id": list(sc), "status": ["FINISHED"] * 3 + ["CUT", "WD"]})
    d = v.actual_draws(rounds, res, ev)
    assert [int(d.col(p, "FINISH")[0]) for p in "abcdw"] == [1, 2, 2, 1001, 1001]
    assert v.px.top_k_codes(d, "b", 2)[0] == .5
    assert [int(d.col(p, "MADE_CUT")[0]) for p in "abcdw"] == [1, 1, 1, 0, 0]
    assert v.px.matchup_codes(d, "d", "w")[0] == 1 and v.px.matchup_codes(d, "b", "c")[0] == v.px.NO_ACTION
    with pytest.raises(ValueError, match="FINISHER_MISSING"):
        v.actual_draws(rounds, res.assign(status="FINISHED"), ev)
    with pytest.raises(ValueError, match="CUT_RULE_MISSING"):
        v.cuts_of(ev.to_frame().T.assign(cut_after=None).iloc[0])


def test_withdrawal_after_36_holes_keeps_a_made_cut():
    ev = pd.Series(dict(event_id="e", event_end="2024-01-04", rounds=4, cut_after=2, cut_top=2, cut_within=None))
    sc = {"a": (70, 70, 70, 70), "b": (71, 71, 71, 71), "d": (75, 75), "w": (70, 71), "x": (75, 76), "y": (72, 73)}
    rounds = pd.DataFrame([(p, i + 1, s) for p, x in sc.items() for i, s in enumerate(x)],
                          columns=["player_id", "round", "strokes"])
    res = pd.DataFrame({"player_id": list(sc), "status": ["FINISHED", "FINISHED", "CUT", "WD", "DQ", "WD"]})
    with pytest.raises(ValueError, match="CUT_STATUS_UNKNOWN"):     # y sits between the made and missed totals
        v.actual_draws(rounds, res, ev)
    d = v.actual_draws(rounds[rounds["player_id"] != "y"], res[res["player_id"] != "y"], ev)
    assert [int(d.col(p, "MADE_CUT")[0]) for p in "abdwx"] == [1, 1, 0, 1, 0]
    assert v.px.cut_codes(d, "w")[0] == 1


def test_walk_forward_beats_equal_golfers_and_ignores_the_future(data):
    rounds, events, results, truth = data
    ids = list(events["event_id"][40:46])
    w = v.walk_forward(rounds, events, results, ids, n=400, truth=truth)
    s = v.summarize(w, reps=200)
    assert set(s) == set(v.MARKETS)
    assert s["MAKE_CUT"]["vs_uniform"]["mean"] < 0 and s["TOP_20"]["vs_uniform"]["mean"] < 0
    assert s["TOP_20"]["mean_p"] == pytest.approx(.2, abs=.002) and s["TOP_20"]["mean_y"] == pytest.approx(.2)
    changed = rounds.copy()
    changed.loc[changed["event_id"] > ids[0], "strokes"] = 90
    first = w[w["event_id"] == ids[0]]
    again = v.walk_forward(changed, events, results, ids[:1], n=400, truth=truth)
    assert np.allclose(first["p"], again["p"]) and np.allclose(first["p_raw"], again["p_raw"])


def test_calibration_slope():
    rng = np.random.default_rng(1)
    q = rng.uniform(.05, .95, 40_000)
    y = (rng.random(len(q)) < q).astype(float)
    assert v.calibration_slope(q, y) == pytest.approx((0, 1), abs=.05)
    logit = np.log(q / (1 - q)) * 2                     # twice too confident
    assert v.calibration_slope(1 / (1 + np.exp(-logit)), y)[1] == pytest.approx(.5, abs=.03)
