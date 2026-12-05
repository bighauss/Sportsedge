"""Gate regressions for n2_enroll (owner audit #57 c7447142604). Synthetic inputs only; no real rows."""
import datetime as dt, unittest

import n2_enroll as E

UTC = dt.timezone.utc
KICK = dt.datetime(2026, 12, 6, 18, 0, tzinfo=UTC)                      # CHI @ GB, Dec 6 13:00 ET
KO = {("CHI", "GB"): [("2026_14_CHI_GB", dt.date(2026, 12, 6), KICK)]}


def row(t="11:00 AM", **kw):
    r = dict(player="Some Receiver", team="CHI Bears", game="CHI Bears @ GB Packers", market="Receptions",
             line="4.5", over_price="-115", under_price="-105", capture_time_ct=t)
    r.update(kw)
    return r


def receipt(date="2026-12-06", file_utc="2026-12-06T17:10:00Z"):
    return dict(capture_date=date, file_receipt_utc=file_utc)


PRED = dt.datetime(2026, 12, 6, 17, 30, tzinfo=UTC)


class Gate(unittest.TestCase):
    def reasons(self, rows, rc=None, pred=PRED):
        return [g[4] for g in E.gate_rows(rows, rc or receipt(), KO, pred)]

    def test_valid_row_passes(self):
        self.assertEqual(self.reasons([row()]), [[]])

    def test_capture_before_freeze_rejected(self):               # owner case (a): Dec 5 noon CT
        why = self.reasons([row("12:00 PM")], receipt("2026-12-05", "2026-12-05T18:30:00Z"))[0]
        self.assertIn("CAPTURE_NOT_AFTER_FREEZE", why)

    def test_capture_after_kickoff_rejected(self):               # owner case (b): Dec 6 4pm CT
        why = self.reasons([row("04:00 PM")], receipt(file_utc="2026-12-06T22:10:00Z"),
                           pred=dt.datetime(2026, 12, 6, 22, 30, tzinfo=UTC))[0]
        self.assertIn("CAPTURE_NOT_BEFORE_KICKOFF", why)
        self.assertIn("PREDICTION_NOT_BEFORE_KICKOFF", why)

    def test_capture_exactly_at_kickoff_rejected(self):
        why = self.reasons([row("12:00 PM")], receipt(file_utc="2026-12-06T18:00:00Z"),
                           pred=dt.datetime(2026, 12, 6, 18, 1, tzinfo=UTC))[0]
        self.assertIn("CAPTURE_NOT_BEFORE_KICKOFF", why)

    def test_fanduel_rejected(self):                             # owner case (c)
        self.assertIn("NOT_DRAFTKINGS_OR_CONFLICTING_BOOK_LABELS", self.reasons([row(book="FanDuel")])[0])

    def test_naive_capture_utc_rejected(self):
        self.assertIn("BAD_OR_NAIVE_CAPTURE_TIME", self.reasons([row(capture_utc="2026-12-06T17:00:00")])[0])

    # --- owner audit #57 c7447216231: five further counterexamples ---
    def test_contradictory_capture_times_rejected(self):
        why = self.reasons([row("04:00 PM", capture_utc="2026-12-06T17:00:00Z")])[0]
        self.assertIn("CONTRADICTORY_CAPTURE_TIMES", why)

    def test_agreeing_capture_times_pass(self):
        self.assertEqual(self.reasons([row("11:00 AM", capture_utc="2026-12-06T17:00:00Z")]), [[]])

    def test_conflicting_book_labels_rejected(self):
        why = self.reasons([row(book="DraftKings", sportsbook="FanDuel")])[0]
        self.assertIn("NOT_DRAFTKINGS_OR_CONFLICTING_BOOK_LABELS", why)

    def test_team_outside_game_rejected(self):
        self.assertIn("PLAYER_TEAM_NOT_IN_GAME", self.reasons([row(team="DAL Cowboys")])[0])

    def test_numerically_equal_lines_with_conflicting_prices_rejected(self):
        why = self.reasons([row(line="2.5"), row(line="2.50", over_price="-130", under_price="+105")])
        self.assertTrue(all("CONFLICTING_DUPLICATE_IDENTITY" in w for w in why))

    def test_two_different_lines_same_player_market_rejected(self):
        why = self.reasons([row(line="4.5"), row(line="5.5")])
        self.assertTrue(all("CONFLICTING_DUPLICATE_IDENTITY" in w for w in why))

    def test_nan_and_inf_odds_quarantined_not_crash(self):
        for bad in ("NaN", "nan", "inf", "-Infinity"):
            self.assertIn("INVALID_OR_ONE_SIDED_ODDS", self.reasons([row(over_price=bad)])[0])

    def test_nan_line_quarantined(self):
        self.assertIn("INVALID_LINE", self.reasons([row(line="nan")])[0])

    def test_invalid_odds_rejected(self):
        self.assertIn("INVALID_OR_ONE_SIDED_ODDS", self.reasons([row(over_price="-50")])[0])
        self.assertIn("INVALID_OR_ONE_SIDED_ODDS", self.reasons([row(under_price="")])[0])

    def test_conflicting_duplicates_all_rejected(self):
        why = self.reasons([row(), row(over_price="-120", under_price="+100")])
        self.assertTrue(all("CONFLICTING_DUPLICATE_IDENTITY" in w for w in why))

    def test_exact_duplicate_keeps_one(self):
        why = self.reasons([row(), row()])
        self.assertEqual(why[0], []); self.assertEqual(why[1], ["EXACT_DUPLICATE_COPY"])

    def test_prediction_must_follow_file_receipt(self):
        why = self.reasons([row()], receipt(file_utc="2026-12-06T17:40:00Z"))[0]
        self.assertIn("FILE_RECEIPT_NOT_BEFORE_PREDICTION", why)

    def test_capture_after_file_receipt_rejected(self):
        why = self.reasons([row("11:30 AM")], receipt(file_utc="2026-12-06T17:10:00Z"))[0]
        self.assertIn("CAPTURE_AFTER_FILE_RECEIPT", why)

    def test_unscheduled_game_rejected(self):
        self.assertIn("NO_UNIQUE_SCHEDULED_GAME", self.reasons([row(game="DAL Cowboys @ GB Packers")])[0])


if __name__ == "__main__":
    unittest.main()
