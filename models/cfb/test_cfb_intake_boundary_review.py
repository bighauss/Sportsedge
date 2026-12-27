"""Synthetic exact-main intake boundary regressions, no real captures."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import cfb_dk_csv_intake as C
GAMES=[dict(id=1,awayTeam='Alpha',homeTeam='Beta',startDate='2026-12-19T20:00:00Z',startTimeTBD=False)]
def row(**kw):
    r=dict(player='',team='',game='Alpha @ Beta',market='Spread',line='-3.5',over_price='-110',under_price='-110',capture_time_ct='08:58 AM')
    r.update(kw);return r
def convert(rows,games=GAMES,**kwargs):
    return C.convert(rows,games,'2026-12-19','2026-12-19T15:00:00Z',**kwargs)


class IntakeBoundary(unittest.TestCase):
    def test_duplicate_canonical_fixture_quarantined(self):
        for other in (row(game="ALPHA @ beta"),row(game="Beta @ Alpha",line="3.5")):
            with self.subTest(other=other), self.assertRaisesRegex(C.IntakeError,"DUPLICATE_GAME_LABEL"):
                convert([row(),other])     # #866 refuses the file

    def test_invalid_mainline_refused(self):
        for changes in (dict(market="Total",line="-2.5"),dict(line="-3.5000000000000001")):
            with self.subTest(changes=changes), self.assertRaises(C.IntakeError): convert([row(**changes)])

    def test_unusable_market_held_with_a_reason(self):
        for changes,why in ((dict(line=""),"NO_LINE"),(dict(market="Moneyline",line="1.5"),"MONEYLINE_LINE_NOT_EMPTY")):
            with self.subTest(why=why):
                lines,report=convert([row(**changes)])
                assert lines==[] and any(why in state for _,state in report)

    def test_cli_duplicate_header_refused_offline(self):
        with tempfile.TemporaryDirectory() as d:
            r=row();cols=list(r)
            board=Path(d)/"board.csv"; games=Path(d)/"games.json";out=Path(d)/"out.json"
            with board.open("w",newline="") as f:
                w=csv.writer(f); w.writerow(cols+["over_price"]);w.writerow([r[x] for x in cols]+["+150"])
            games.write_text(json.dumps(GAMES))
            proc=subprocess.run([sys.executable,C.__file__,str(board),"--capture-date","2026-12-19","--season","2026",
                                 "--cfbd-games",str(games),"--out",str(out)],capture_output=True)
            assert proc.returncode==2 and not out.exists()

    def test_rematch_different_date_not_inferred(self):
        games=GAMES+[dict(GAMES[0],id=2,startDate='2027-01-02T20:00:00Z')]
        assert convert([row()],games)==([], [('Alpha @ Beta','AMBIGUOUS_CFBD_GAME')])

    def test_equivalent_main_line_duplicate(self):
        lines,_=convert([row(),row(line="-3.50")])
        assert len(lines)==1 and lines[0]["spread"]==-3.5

    def test_one_sided_no_empty_game_success(self):
        lines,report=convert([row(under_price="")])
        assert lines==[] and any("ONE_SIDED" in state for _,state in report)
        assert ("Alpha @ Beta","OK") not in report

    def test_held_market_does_not_drop_valid_main(self):
        lines,report=convert([row(under_price=""),row(market="Total",line="40.5")])
        assert len(lines)==1 and "spread" not in lines[0] and lines[0]["overUnder"]==40.5
        assert any("ONE_SIDED" in state for _,state in report)

    def test_unbound_tt_no_fake_ok(self):
        lines,report=convert([row(market="Team Total",team="Unknown",line="20.5")])
        assert lines==[] and any("TEAM_TOTAL_TEAM_NOT_IN_GAME" in state for _,state in report)

    def test_mainline_scope_excludes_late_alt_before_clocks(self):
        lines,report=convert([row(),row(market="Alt Spread",line="-6.5",capture_time_ct="11:00 AM"),
                            row(market="ALT_SPREAD",line="-6.5",capture_time_ct="bad")],mainline_only=True)
        assert len(lines)==1 and lines[0]["spread"]==-3.5 and "altSpreads" not in lines[0]
        assert sum("OWNER_EXCLUDED_ALT" in state for _,state in report)==2

    def test_legacy_replay_keeps_historical_alt(self):
        lines,_=convert([row(),row(market="Alt Spread",line="-6.5")])
        assert len(lines[0]["altSpreads"])==1


if __name__=="__main__":
    unittest.main()
