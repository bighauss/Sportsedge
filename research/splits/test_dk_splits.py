"""DK Network public betting-splits capture/parse (forward-only lane; PAPER/0u). Synthetic markup only."""
import os, stat, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
import dk_splits as D  # noqa: E402


def side(sel, odds, h, b):
    return (f'<div class="tb-sodd grid"> <div class="tb-slipline min-w-0">{sel}</div> <div> <a>{odds}</a> </div>'
            f' <div>{h}% <div class="tb-progress"><div style="width: {h}%"></div></div> </div>'
            f' <div>{b}% <div class="tb-progress"><div style="width: {b}%"></div></div> </div> </div>')


def market(name, *sides):
    return (f'<div class="py-2.5"> <div class="mb-1 text-brand-orange"> {name} </div> <div class="tb-sm">'
            + "".join(sides) + '</div></div>')


def event(title, when, *markets):
    return (f'<div class="tb-se rounded-lg"> <div class="tb-se-title"> <h5> <a href="x"> {title} </a> </h5>'
            f' <span class="shrink-0">{when}</span> </div> <div class="tb-se-head"><div>Selection</div></div>'
            f' <div class="tb-market-wrap">' + "".join(markets) + '</div></div>')


PAGE = ("<html><body>" + event("Mercyhurst @ Syracuse", "Sat 12/12 · 5:00 PM ET",
        market("Moneyline", side("Syracuse", "&minus;7600", 100, 100), side("Mercyhurst", "+2700", 0, 0)),
        market("Spread", side("Syracuse -23.5", "&minus;109", 61, 55), side("Mercyhurst +23.5", "−111", 39, 45)),
        market("Total", side("Over 133.5", "−116", 40, 30), side("Under 133.5", "−105", 60, 70)))
        + event("Kansas @ UConn", "Sat 12/12 · 8:00 PM ET",
                market("Moneyline", side("UConn", "−200", 55, 70), side("Kansas", "+164", 45, 30)))
        + "</body></html>").encode()


class Parse(unittest.TestCase):
    def test_rows(self):
        rows, bad = D.parse(PAGE)
        self.assertEqual(bad, [])
        self.assertEqual(len(rows), 8)
        r = rows[2]
        self.assertEqual((r["event"], r["start_text"], r["market"], r["selection"], r["odds"], r["handle_pct"], r["bets_pct"]),
                         ("Mercyhurst @ Syracuse", "Sat 12/12 · 5:00 PM ET", "Spread", "Syracuse -23.5", -109, 61, 55))
        self.assertEqual(rows[0]["odds"], -7600)            # HTML minus entity and unicode minus both parse
        self.assertEqual(rows[-1]["odds"], 164)

    def test_malformed_side_reported_not_guessed(self):
        bad_page = PAGE.replace(b"61% <div", b"n/a <div", 1)
        rows, bad = D.parse(bad_page)
        self.assertEqual(len(rows), 7)
        self.assertEqual(bad[0]["reason"], "SPLITS_SIDE_UNPARSED")

    def test_pct_pairs_must_sum_to_100(self):
        rows, _ = D.parse(PAGE.replace(b"39% <div", b"30% <div", 1))
        self.assertIn("HANDLE_PCT_PAIR_NOT_100", {f for r in rows for f in r["flags"]})

    def test_divergence_flag(self):
        self.assertEqual(D.money_vs_tickets(70, 45), 25)     # handle% minus bets%: money heavier than tickets


class Archive(unittest.TestCase):
    def test_private_write_with_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            rec = D.archive(Path(d) / "cap", [("https://dknetwork.draftkings.com/x?tb_page=1", PAGE)],
                            captured_utc="2026-12-12T21:00:00Z")
            p = Path(d) / "cap" / rec["pages"][0]["file"]
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
            self.assertEqual(rec["pages"][0]["sha256"], D.sha(PAGE))
            self.assertEqual(rec["label"], "DK_SPLITS_PRIVATE_PAPER_0U")


if __name__ == "__main__":
    unittest.main()
