import csv
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from sportsedge.control_center_capture import (
    CaptureReceipt, EventBinding, CaptureError, preflight, check_checkout,
)

START="2026-12-14T23:40:00Z"
END="2026-12-14T23:45:00Z"
POST="2026-12-14T23:46:00Z"
NOW="2026-12-14T23:47:00Z"
TIP="2026-12-15T00:20:00Z"
HDR=["game","market","team","player","line","over_price","under_price","captured_utc"]
BASE=["Away @ Home","Spread","","","-3.5","-110","-110",START]

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def csv_bytes(rows, header=HDR):
    out=io.StringIO()
    w=csv.writer(out,lineterminator="\n");w.writerow(header);w.writerows(rows)
    return out.getvalue().encode()

def rec(raw,count=1,sport="NFL",post=POST):
    return CaptureReceipt(sport,"DK",digest(raw),len(raw),count,START,END,post,
                          "HOME_SPREAD_HOME_FIRST_TOTAL_OVER_FIRST")

def event(tip=TIP, away="Away", home="Home", event_id="fixture"):
    return EventBinding(event_id,away,home,tip)

class CaptureTests(unittest.TestCase):
    def test_receipt_and_both_sports_census(self):
        raw=csv_bytes([BASE])
        for sport in ("NFL","CBB"):
            report=preflight(raw,rec(raw,sport=sport),[event()],NOW)
            self.assertEqual(report["counts"],{"READY_FOR_NATIVE_CHECKS":1})
            self.assertEqual(report["raw_sha256"],digest(raw))
            self.assertEqual(report["status"],"BYTE_VERIFIED_SOURCE_UNATTESTED")
            self.assertNotIn("-110",str(report))
            self.assertNotIn("Away",str(report))

    def test_no_guessed_time_or_price(self):
        partial=BASE.copy(); partial[1]="Receiving Yards"; partial[3]="Player"; partial[4]="20.5"
        partial[6]="";partial[7]=""
        missing=BASE.copy();missing[1]="Total";missing[5]=missing[6]=""
        malformed=BASE.copy();malformed[1]="Moneyline";malformed[5]="+110.5"
        bad_time=BASE.copy();bad_time[1]="1H Spread";bad_time[7]="2026-12-14T23:50:00Z"
        raw=csv_bytes([partial,missing,malformed,bad_time])
        r=preflight(raw,rec(raw,4),[event()],NOW)
        self.assertEqual(r["counts"],{"ONE_SIDED_NATIVE_REVIEW":1,"NO_PRICE":1,
                                      "PRICE_INVALID":1,"ROW_CLOCK_OUTSIDE_RECEIPT":1})
        self.assertEqual(r["row_clock_upper_bound_only"],1)
        self.assertEqual(sum(r["counts"].values()),4)

    def test_receipt_bytes_and_schema_block(self):
        raw=csv_bytes([BASE])
        for b,r in [(raw+b" ",rec(raw)),(raw,rec(raw,2))]:
            with self.assertRaises(CaptureError): preflight(b,r,[event()],NOW)
        bad=csv_bytes([BASE],HDR[:-1]+["game"])
        with self.assertRaises(CaptureError): preflight(bad,rec(bad),[event()],NOW)
        bad=csv_bytes([BASE+["extra"]])
        with self.assertRaises(CaptureError): preflight(bad,rec(bad),[event()],NOW)

    def test_receipt_must_precede_kickoff_and_current_time(self):
        raw=csv_bytes([BASE])
        # Raw capture itself was pre-tip; receipt was posted too late.
        report=preflight(raw,rec(raw),[event("2026-12-14T23:45:30Z")],NOW)
        self.assertEqual(report["counts"],{"RECEIPT_NOT_PREGAME":1})
        report=preflight(raw,rec(raw),[event()],TIP)
        self.assertEqual(report["counts"],{"EVENT_STARTED":1})
        with self.assertRaises(CaptureError):
            preflight(raw,rec(raw),[event()],"2026-12-14T23:45:59Z")

    def test_no_fuzzy_or_reversed_schedule_join(self):
        raw=csv_bytes([BASE])
        for events in ([],[event(away="Home",home="Away")],[event(),event(event_id="another")]):
            report=preflight(raw,rec(raw),events,NOW)
            self.assertEqual(report["counts"],{"EVENT_IDENTITY_UNVERIFIED":1})

    def test_duplicate_main_slots_hold_all_but_alt_rungs_separate(self):
        second=BASE.copy();second[4]="-4.5"
        alt=BASE.copy();alt[1]="Alt Spread"
        alt2=alt.copy();alt2[4]="-4.5"
        raw=csv_bytes([BASE,second,alt,alt2])
        report=preflight(raw,rec(raw,4),[event()],NOW)
        self.assertEqual(report["counts"],{"DUPLICATE_MARKET_SLOT":2,"READY_FOR_NATIVE_CHECKS":2})

    def test_orientation_and_main_alias_cannot_hide_duplicates(self):
        first=BASE+["FG"]
        other=BASE.copy()+[""];other[1]="Game Spread";other[2]="Home";other[4]="-4.5"
        raw=csv_bytes([first,other],HDR+["period"])
        self.assertEqual(preflight(raw,rec(raw,2),[event()],NOW)["counts"],
                         {"DUPLICATE_MARKET_SLOT":2})
        with self.assertRaises(CaptureError):
            CaptureReceipt("CBB","DK",digest(raw),len(raw),2,START,END,POST,"UNKNOWN")

    def test_explicit_period_conflict_and_cbb_alt_owner_scope(self):
        first=BASE+["1H"]
        alt=BASE.copy()+["FG"];alt[1]="Alt Spread"
        raw=csv_bytes([first,alt],HDR+["period"])
        self.assertEqual(preflight(raw,rec(raw,2,sport="CBB"),[event()],NOW)["counts"],
                         {"PERIOD_IDENTITY_CONFLICT":1,"CBB_ALT_OWNER_SCOPE":1})

    def test_non_dk_row_and_unverified_book(self):
        raw=csv_bytes([BASE+["FD"]],HDR+["book"])
        self.assertEqual(preflight(raw,rec(raw),[event()],NOW)["counts"],{"BOOK_MISMATCH":1})
        with self.assertRaises(CaptureError):
            CaptureReceipt("CBB","UNKNOWN",digest(raw),len(raw),1,START,END,POST,
                           "HOME_SPREAD_HOME_FIRST_TOTAL_OVER_FIRST")

    def test_legacy_receipt_end_is_upper_bound_not_fabricated_row_timestamp(self):
        raw=csv_bytes([BASE[:-1]],HDR[:-1])
        report=preflight(raw,rec(raw),[event()],NOW)
        self.assertEqual(report["counts"],{"READY_FOR_NATIVE_CHECKS":1})
        self.assertEqual(report["row_clock_upper_bound_only"],1)
        self.assertEqual(report["row_dispositions"],[{"row":1,"status":"READY_FOR_NATIVE_CHECKS"}])

class CheckoutTests(unittest.TestCase):
    def test_cfb_exact_checkout_supported_without_cfb_muse_capture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            def git(*args):
                return subprocess.check_output(["git","-C",d,*args],stderr=subprocess.DEVNULL).decode().strip()
            git("init","-q")
            folder=root/"models/cfb"
            folder.mkdir(parents=True)
            model=folder/"sportsedge_cfb_model.py"; model.write_bytes(b"# model")
            (folder/"cfb_run_it.py").write_bytes(b"# runner")
            git("add",".")
            git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","fixture")
            self.assertEqual(check_checkout(root,"CFB",git("rev-parse","HEAD"),digest(model.read_bytes()))["sport"],"CFB")
            with self.assertRaises(CaptureError):
                raw=csv_bytes([BASE]); rec(raw,sport="CFB")

    def test_clean_exact_checkout_and_dirty_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            def git(*args):
                return subprocess.check_output(["git","-C",d,*args],stderr=subprocess.DEVNULL).decode().strip()
            git("init","-q")
            model=root/"models/nfl/game_model_r2/nfl_game_model.py"
            runner=root/"models/nfl/runit_nfl.py"
            model.parent.mkdir(parents=True);model.write_bytes(b"# synthetic model\n")
            runner.write_bytes(b"# synthetic runner\n")
            git("add",".")
            git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","fixture")
            sha=git("rev-parse","HEAD");model_hash=digest(model.read_bytes())
            result=check_checkout(root,"NFL",sha,model_hash)
            self.assertEqual(result["commit_sha"],sha)
            self.assertEqual(result["runner_sha256"],digest(runner.read_bytes()))
            self.assertEqual(result["status"],"MATCHED_CALLER_APPROVAL_PINS")
            with self.assertRaises(CaptureError): check_checkout(root,"NFL",sha,"a"*64)
            runner.write_bytes(b"# changed\n")
            with self.assertRaises(CaptureError): check_checkout(root,"NFL",sha,model_hash)
            git("restore",str(runner.relative_to(root)))
            (root/"untracked.py").write_text("# extra code")
            with self.assertRaises(CaptureError): check_checkout(root,"NFL",sha,model_hash)

if __name__=="__main__":
    unittest.main()
