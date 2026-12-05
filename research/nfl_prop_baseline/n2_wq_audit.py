"""WalrusQuant point-in-time AUDIT for N2 enrollment rows (owner go, #57). PAPER / 0u / NON_COUNTED.

AUDIT ONLY. Nothing here feeds N2 or changes its prices, gate reasons or enrollment status. N2 (frozen d9bb4127)
reads nflverse injuries/depth; for 2026 the nflverse injury file has no per-row timestamps, so it cannot show
whether a status was public at the DK capture time. WalrusQuant's sportsleader-data snapshots (ESPN injuries,
NFL practice reports, ESPN depth charts) carry valid_from / valid_to, the times WalrusQuant first and last saw
each state, so they give an independent "what was visible at capture" view.

Per priced row (as of capture_utc: valid_from <= t and (valid_to is null or valid_to > t)):
  WQ_NO_ESPN_ID                         gsis -> espn mapping (nflverse players.csv) missing
  WQ_DEPTH_STALE_AT_CAPTURE             the TEAM's '3WR 1TE' chart was last confirmed > 36 h before capture, or its
                                        age is unknown; depth comparison is then SKIPPED (unknown = unavailable)
  WQ_INJURY_FEED_STALE                  the injury feed's newest confirmation at/before capture is > 36 h old or
                                        unknown; injury comparisons are then SKIPPED
  (Freshness is tracked per feed and, for depth, per team: a fresh injury row never vouches for an old chart.
   A row with valid_from <= t confirms its state up to min(last_seen, t).)
  WQ_INJURY_FEED_INCOMPLETE             fewer than 28 teams have ESPN injury rows first seen in the 7 days before
                                        capture; injury comparisons are then SKIPPED (fail closed, no status flags).
                                        Observed 2026-12-05: since ~2026-11-04 the feed holds only the 25 newest
                                        ESPN entries per scrape (2-4 teams a day); week-13 agreement with nflverse 31/151.
  WQ_INJURY_STATUS_DIFFERS              WQ ESPN game status at capture != nflverse status N1 used
  NFLVERSE_STATUS_NOT_VISIBLE_AT_CAPTURE  ...and WQ only showed that nflverse status AFTER capture (look-ahead risk)
  WQ_TEAM_DEPTH_NOT_OBSERVED            no WQ '3WR 1TE' chart for the team at capture
  WQ_DEPTH_RANK_DIFFERS                 WQ best offensive rank at capture != N2's depth_rank (None = not on chart);
                                        WR rank flattened as nflverse does: (depth - 1) * 3 + slot (wr1/wr2/wr3)
  WQ_TEAMMATE_STATUS_DIFFERS            a teammate's nflverse status (feeds N1's vacated share V) != WQ at capture
  NFLVERSE_TEAMMATE_NOT_VISIBLE_AT_CAPTURE  ...and WQ only showed that teammate status AFTER capture
WQ injury rows are append-only (valid_to almost never set): status at t = the row with the latest valid_from <= t.
Both depth files are ESPN-derived (nflverse 2026 depth carries espn_id), so this checks TIMING (what was visible
at capture), not source independence. Values compared are recorded beside the flags. Input files are SHA-256 checked against the WQ manifest.
"""
import csv, datetime as dt, hashlib, json
from pathlib import Path

OFF_POS = {"QB", "RB", "WR", "TE", "FB"}
FORMATION = "3WR 1TE"
TEAM = {"WSH": "WAS", "LAR": "LA"}            # ESPN -> nflverse abbreviations
STATUS = {"Out": "Out", "Injured Reserve": "Out", "Suspension": "Out", "Doubtful": "Doubtful",
          "Questionable": "Questionable", "Active": "", "": ""}
STALE = dt.timedelta(hours=36)
COVER_DAYS, COVER_TEAMS = 7, 28


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def manifest_check(manifest, season, files):
    """files: {dataset: path}. Returns {dataset: {sha256, manifest_sha256, match, updated_at}} + manifest meta."""
    m = json.loads(Path(manifest).read_text())
    ent = {f["path"]: f for f in m.get("files", [])}
    out = dict(manifest_sha256=sha256(manifest), manifest_generated_at=m.get("generated_at"))
    for ds, p in files.items():
        e = ent.get(f"nfl/{ds}/{season}.parquet", {})
        s = sha256(p)
        out[ds] = dict(sha256=s, manifest_sha256=e.get("sha256"), match=s == e.get("sha256"), updated_at=e.get("updated_at"))
    return out


def _asof(df, t):
    return df[(df.valid_from <= t) & (df.valid_to.isna() | (df.valid_to > t))]


class WQ:
    def __init__(self, inj_parquet, depth_parquet, players_csv):
        import pandas as pd
        self.pd = pd
        inj = pd.read_parquet(inj_parquet)
        self.inj = inj[inj.source == "espn"].dropna(subset=["player_id"]).copy()
        self.inj["pid"] = self.inj.player_id.astype("int64")
        d = pd.read_parquet(depth_parquet)
        self.dep = d[(d.formation == FORMATION)].copy()
        self.dep["team"] = self.dep.team_abbr.map(lambda x: TEAM.get(x, x))
        self.dep_off = self.dep[self.dep.position.isin(OFF_POS)].copy()
        wr = self.dep_off.slot.str.fullmatch(r"wr[123]")
        self.dep_off["rank"] = self.dep_off.depth
        self.dep_off.loc[wr, "rank"] = (self.dep_off.depth[wr] - 1) * 3 + self.dep_off.slot[wr].str[2].astype(int)
        self.espn = {}
        with open(players_csv) as f:
            for r in csv.DictReader(f):
                e = (r.get("espn_id") or "").strip()
                if e:
                    try:
                        self.espn[r["gsis_id"]] = int(float(e))
                    except ValueError:
                        pass

    @staticmethod
    def confirmed(df, t):
        """Latest time <= t at which a row of df was confirmed present; None = unknown."""
        z = df[(df.valid_from <= t)]
        if not len(z):
            return None
        c = z.last_seen.where(z.last_seen.isna() | (z.last_seen <= t), t)   # seen across t -> confirmed at t
        c = c.dropna()
        return c.max() if len(c) else None

    def injury_teams(self, t):
        w = self.inj[(self.inj.valid_from <= t) & (self.inj.valid_from > t - dt.timedelta(days=COVER_DAYS))]
        return int(w.team_abbr.nunique())

    def status(self, espn_id, t, nfl):
        """(WQ status at t, nflverse status shown by WQ only after t)"""
        mine = self.inj[self.inj.pid == espn_id]
        now = _asof(mine, t).sort_values("valid_from")
        wq = STATUS.get(now.status.iloc[-1], now.status.iloc[-1]) if len(now) else ""
        later = mine[mine.valid_from > t]
        return wq, bool(nfl and wq != nfl and any(STATUS.get(s, s) == nfl for s in later.status))

    def audit(self, gsis, team, capture_utc, nfl_status, n2_rank, team_statuses=None):
        """team_statuses: nflverse {gsis: status} for the player's team-week (what N1 read)."""
        t = self.pd.Timestamp(capture_utc)
        flags, out = [], dict(nflverse_status=nfl_status or "", n2_depth_rank=n2_rank)
        ci = self.confirmed(self.inj, t)
        out["wq_injury_confirmed_utc"] = ci.isoformat() if ci is not None else None
        out["wq_injury_teams_7d"] = self.injury_teams(t)
        inj_ok = True
        if ci is None or ci < t - STALE:
            flags.append("WQ_INJURY_FEED_STALE"); inj_ok = False
        if out["wq_injury_teams_7d"] < COVER_TEAMS:
            flags.append("WQ_INJURY_FEED_INCOMPLETE"); inj_ok = False   # fail closed: no injury comparison at all
        if inj_ok:
            diff, late = [], []
            for g, st in sorted((team_statuses or {}).items()):
                if g == gsis or g not in self.espn:
                    continue
                w, lt = self.status(self.espn[g], t, STATUS.get(st, st))
                if w != STATUS.get(st, st):
                    diff.append(g); late += [g] if lt else []
            if diff:
                flags.append("WQ_TEAMMATE_STATUS_DIFFERS"); out["teammates_status_differs"] = diff
            if late:
                flags.append("NFLVERSE_TEAMMATE_NOT_VISIBLE_AT_CAPTURE")
        e = self.espn.get(gsis)
        out["espn_id"] = e
        if e is None:
            flags.append("WQ_NO_ESPN_ID")
            return dict(out, flags=flags)
        if inj_ok:                                           # ESPN game status visible at capture; no row = not listed
            nfl = STATUS.get(nfl_status or "", nfl_status or "")
            wq, late = self.status(e, t, nfl)
            out["wq_status_at_capture"] = wq
            if wq != nfl:
                flags.append("WQ_INJURY_STATUS_DIFFERS")
            if late:
                flags.append("NFLVERSE_STATUS_NOT_VISIBLE_AT_CAPTURE")
        # depth: best offensive rank on the team's '3WR 1TE' chart at capture
        tm = _asof(self.dep[self.dep.team == team], t)
        if not len(tm):
            flags.append("WQ_TEAM_DEPTH_NOT_OBSERVED")
            return dict(out, wq_depth_rank=None, flags=flags)
        cd = self.confirmed(tm, t)
        out["wq_depth_confirmed_utc"] = cd.isoformat() if cd is not None else None
        if cd is None or cd < t - STALE:
            flags.append("WQ_DEPTH_STALE_AT_CAPTURE")
            return dict(out, wq_depth_rank=None, flags=flags)
        me = _asof(self.dep_off[(self.dep_off.team == team) & (self.dep_off.player_id == e)], t)
        rank = int(me["rank"].min()) if len(me) else None
        out["wq_depth_rank"] = rank
        if rank != n2_rank:
            flags.append("WQ_DEPTH_RANK_DIFFERS")
        return dict(out, flags=flags)
