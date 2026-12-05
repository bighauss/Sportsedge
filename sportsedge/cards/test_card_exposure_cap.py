import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import card_exposure_cap as X  # noqa: E402
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("ref_cap", ROOT / "research" / "card_exposure" / "exposure_cap.py")
REF = importlib.util.module_from_spec(spec); spec.loader.exec_module(REF)
DEC4 = [r for r in json.loads((ROOT / "research/card_exposure/dec4_cbb_card_ranked_rows.json").read_text())
        if r["section"] == "ranked"]


def test_matches_verified_reference_on_dec4_card_for_every_cap():
    for cap in (None, 1, 2, 3, 4):
        rows = sorted((dict(r) for r in DEC4), key=lambda r: r["rank"])
        ranked, demoted = X.cap_ranked(rows, cap)
        rr, rd = REF.apply_cap([dict(r) for r in DEC4], cap)
        assert [r["rank"] for r in ranked] == [r["rank"] for r in rr]
        assert [r["rank"] for r in demoted] == [r["rank"] for r in rd]


def test_default_cap_and_scope():
    assert X.CAP == 3 and X.CAPPED_SPORTS == ("CBB", "CFB", "NFL")


def test_missing_game_key_fails_closed():
    try:
        X.cap_ranked([dict(game="")], 3)
    except ValueError as e:
        assert "GAME_KEY_MISSING" in str(e)
    else:
        raise AssertionError


def test_postprocess_cfb_shape_moves_rows_never_drops():
    rows = [dict(rank=i, game="A" if i % 2 else "B", pick=str(i)) for i in range(1, 11)]
    doc = {"card": {"rows": [dict(r) for r in rows]}}
    X.postprocess(doc, "card.rows", "rank")
    c = doc["card"]
    assert [r["rank"] for r in c["rows"]] == list(range(1, 7))
    assert [r["original_rank"] for r in c["rows"]] == [1, 2, 3, 4, 5, 6]
    assert [r["original_rank"] for r in c["rows_unranked_exposure_cap"]] == [7, 8, 9, 10]
    assert all(r["rank"] is None for r in c["rows_unranked_exposure_cap"])
    assert c["exposure_cap_rule"]["demoted"] == 4
    assert sorted(r["pick"] for r in c["rows"] + c["rows_unranked_exposure_cap"]) == sorted(r["pick"] for r in rows)


def test_cli_refuses_to_overwrite(tmp_path):
    import subprocess
    card = tmp_path / "c.json"; card.write_text(json.dumps({"card": {"rows": [dict(rank=1, game="A")]}}))
    out = tmp_path / "o.json"; out.write_text("prior")
    r = subprocess.run([sys.executable, str(HERE / "card_exposure_cap.py"), str(card), "--rows-path", "card.rows",
                        "--rank", "rank", "--out", str(out)], capture_output=True, text=True)
    assert r.returncode != 0 and out.read_text() == "prior"
