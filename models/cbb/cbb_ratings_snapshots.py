"""Owner-delivered daily Torvik / Haslametrics snapshots -> point-in-time ratings table. PAPER / 0u.

The owner's own job (not this repository, not GitHub) pulls Torvik team_results.csv (06:21 CT) and
Haslametrics ratings.xml (06:26 CT) and saves, per day, the original bytes, a parsed CSV and a
manifest. This module only READS those folders: it never fetches either site. Each manifest's raw
file is hash-checked and re-parsed with the existing archiver parsers (the delivered parsed CSV is
not trusted). The result is CROSS-CHECK input only; nothing here changes a card, a probability, a
selection or a stake (CBB card model weight stays 0).

Accepted manifest (``manifest.json`` anywhere under the delivered root; one per source per pull):
    {"source": "torvik_team_results" | "haslametrics_ratings", "vintage_date": "YYYY-MM-DD" (CT),
     "capture_utc": "YYYY-MM-DDTHH:MM:SSZ", "state": "CAPTURED" | anything else (= refusal),
     "late_pull": true|false (or "labels": [..., "late-pull"]),
     "raw_file": "<name beside the manifest>", "raw_sha256": "<64 hex, optional 'sha256:' prefix>"}

Also accepted: the owner's daily-job files as actually delivered (Drive "SportsEdge ratings
snapshots (private)"), one flat manifest per source per day beside its raw file:
    torvik_YYYY-MM-DD.json       + torvik_YYYY-MM-DD.csv        (Torvik team_results.csv)
    haslametrics_YYYY-MM-DD.json + haslametrics_YYYY-MM-DD.xml  (Haslametrics ratings.xml)
    {"url", "pulled_at_utc", "as_of_local_date", "as_of_timezone": "America/Chicago", "bytes",
     "sha256", "team_rows", "evidence_state": "verified-by-pull", "route", "last_modified",
     Torvik also "season_year", "games_played_total"; Haslametrics also "file_as_of"}
The file name, url host and date must agree; bytes, sha256 and team_rows are checked against the raw
file. Haslametrics "file_as_of" older than the pull date is flagged (the data is that old).

    python models/cbb/cbb_ratings_snapshots.py import DELIVERED_DIR --out PRIVATE_DIR
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sportsedge.data.public_snapshot_archiver import (  # noqa: E402
    SnapshotError, _private_dir, _write, parse_haslametrics, parse_torvik)
from research.crosscheck.hasla_torvik_divergence import FLAG_AT, HCA, norm  # noqa: E402

CT = ZoneInfo("America/Chicago")
LATE_AFTER_CT = time(10, 0)
PARSERS = {"torvik_team_results": (parse_torvik, "adj_tempo"), "haslametrics_ratings": (parse_haslametrics, "pace")}
TOTAL_FLAG_AT = 8.0   # diagnostic display threshold, not fitted (margins reuse FLAG_AT = 5.0)
LABEL = "RATINGS_SNAPSHOT_CROSS_CHECK_ONLY_PAPER_0U_NOT_CARD"
UTC_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _utc(s):
    if not isinstance(s, str) or not UTC_RE.fullmatch(s):
        raise SnapshotError("CAPTURE_UTC_Z_REQUIRED")
    return datetime.fromisoformat(s[:-1] + "+00:00")


def bind_hasla_file_date(rec, body, capture_date, manifest_date=None, *, require_manifest=False):
    """Bind the observed Haslametrics <mydata><dt md="..."/> vendor date to raw bytes.

    The capture receipt and vendor vintage are separate claims. Older source dates
    remain visible diagnostic flags; missing, contradictory or future dates fail closed.
    This does not authenticate the provider, clock, or model.
    """
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise SnapshotError("FILE_AS_OF_XML_INVALID") from None
    if root.tag != "mydata":
        raise SnapshotError("FILE_AS_OF_XML_SCHEMA")
    # A namespaced date-like marker is an unsupported/ambiguous schema, not
    # a second date to interpret. The observed vendor marker is unnamespaced.
    markers = [x for x in root.iter() if isinstance(x.tag, str) and x.tag.rsplit("}", 1)[-1] == "dt"]
    if (len(markers) != 1 or markers[0].tag != "dt" or root.find("dt") is not markers[0]
            or set(markers[0].attrib) != {"md"}
            or len(markers[0]) or (markers[0].text or "").strip()):
        raise SnapshotError("FILE_AS_OF_XML_MISSING_OR_AMBIGUOUS")
    def as_date(value):
        if not isinstance(value, str) or not value.strip():
            raise SnapshotError("FILE_AS_OF_UNREADABLE")
        try:
            return datetime.strptime(value.strip(), "%B %d, %Y").date()
        except ValueError:
            raise SnapshotError("FILE_AS_OF_UNREADABLE") from None
    embedded = as_date(markers[0].get("md"))
    rec["vendor_file_as_of"] = embedded.isoformat()
    if require_manifest and (not isinstance(manifest_date, str) or not manifest_date.strip()):
        raise SnapshotError("FILE_AS_OF_MANIFEST_REQUIRED")
    if manifest_date is not None and as_date(manifest_date) != embedded:
        raise SnapshotError("FILE_AS_OF_MANIFEST_CONFLICT")
    if embedded > capture_date:
        raise SnapshotError("FILE_AS_OF_AFTER_CAPTURE_DATE")
    if embedded < capture_date:
        rec["flags"].append(f"FILE_AS_OF_{embedded.isoformat()}")


def _manifest_json(path):
    """Reject duplicate receipt keys before trusting any date or digest claim."""
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise SnapshotError("DUPLICATE_MANIFEST_KEY")
            out[key] = value
        return out
    def nonfinite(value):
        raise SnapshotError("MANIFEST_NONFINITE_JSON")
    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            nonfinite(value)
        return parsed
    try:
        m = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                       parse_constant=nonfinite, parse_float=finite_float)
    except (json.JSONDecodeError, UnicodeError):
        raise SnapshotError("MANIFEST_JSON_INVALID") from None
    if not isinstance(m, dict):
        raise SnapshotError("MANIFEST_NOT_OBJECT")
    return m


def read_manifest(path):
    """One manifest -> vintage record. Refusals and failed checks are records too, never dropped."""
    path = Path(path)
    rec = {"manifest": str(path), "source": None, "vintage_date": None,
           "capture_utc": None, "raw_sha256": None, "late_pull": False, "flags": [],
           "status": None, "rows": None}
    try:
        m = _manifest_json(path)
        # Keep refusal records safe for hashable grouping and chronology.
        for key in ("source", "vintage_date", "capture_utc"):
            if isinstance(m.get(key), str):
                rec[key] = m[key]
        if rec["source"] not in PARSERS:
            raise SnapshotError("UNKNOWN_SOURCE")
        if rec["vintage_date"] is None:
            raise SnapshotError("VINTAGE_DATE_STRING_REQUIRED")
        vd = date.fromisoformat(rec["vintage_date"])
        if vd.isoformat() != rec["vintage_date"]:
            raise SnapshotError("VINTAGE_DATE_CANONICAL_REQUIRED")
        cap = _utc(rec["capture_utc"])
        labels = m.get("labels", [])
        if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
            raise SnapshotError("MANIFEST_LABELS_STRING_LIST_REQUIRED")
        late = m.get("late_pull", False)
        if type(late) is not bool:
            raise SnapshotError("MANIFEST_LATE_PULL_BOOL_REQUIRED")
        labelled_late = late or "late-pull" in labels
        cap_ct = cap.astimezone(CT)
        if cap_ct.date() != vd:
            raise SnapshotError("VINTAGE_DATE_NOT_CAPTURE_CT_DATE")
        rec["late_pull"] = labelled_late or cap_ct.time() > LATE_AFTER_CT
        if rec["late_pull"] and not labelled_late:
            rec["flags"].append("LATE_BY_CLOCK_UNLABELLED")
        if m.get("state") != "CAPTURED":
            rec["status"] = "REFUSED_MANIFEST"
            rec["refusal_reason"] = str(m.get("state") or m.get("reason") or "")[:200]
            return rec
        raw_file = str(m.get("raw_file") or "")
        if not raw_file or Path(raw_file).name != raw_file:
            raise SnapshotError("RAW_FILE_NAME_REQUIRED")
        want = str(m.get("raw_sha256") or "").removeprefix("sha256:").lower()
        body = (path.parent / raw_file).read_bytes()
        got = hashlib.sha256(body).hexdigest()
        rec["raw_sha256"] = got
        if not re.fullmatch(r"[0-9a-f]{64}", want) or got != want:
            raise SnapshotError("RAW_SHA256_MISMATCH")
        if rec["source"] == "haslametrics_ratings":
            bind_hasla_file_date(rec, body, vd, m.get("file_as_of"))
        parse, tempo = PARSERS[rec["source"]]
        rec["rows"] = [{"team": r["team"], "conf": r["conf"], "adj_oe": r["adj_oe"], "adj_de": r["adj_de"],
                        "tempo": r[tempo]} for r in parse(body)]
        rec["status"] = "CAPTURED_LATE_PULL" if rec["late_pull"] else "CAPTURED"
    except (SnapshotError, ValueError, OSError) as e:
        rec["status"] = "REFUSED_" + (str(e) if isinstance(e, SnapshotError) else type(e).__name__)
    return rec


DAILY_RE = re.compile(r"(torvik|haslametrics)_(\d{4}-\d\d-\d\d)\.json")
DAILY = {"torvik": ("torvik_team_results", ".csv", "barttorvik.com"),
         "haslametrics": ("haslametrics_ratings", ".xml", "haslametrics.com")}


def read_daily(path):
    """One owner daily-job manifest (torvik_/haslametrics_YYYY-MM-DD.json) -> vintage record."""
    path = Path(path)
    kind, day = DAILY_RE.fullmatch(path.name).groups()
    source, ext, host = DAILY[kind]
    rec = {"manifest": str(path), "source": source, "vintage_date": day, "capture_utc": None,
           "raw_sha256": None, "late_pull": False, "flags": [], "status": None, "rows": None}
    try:
        m = _manifest_json(path)
        if isinstance(m.get("pulled_at_utc"), str):
            rec["capture_utc"] = m["pulled_at_utc"]
        if urllib_host(m.get("url")) != host:
            raise SnapshotError("URL_HOST_NOT_SOURCE")
        if m.get("as_of_local_date") != day or m.get("as_of_timezone") != "America/Chicago":
            raise SnapshotError("AS_OF_DATE_NOT_FILE_DATE")
        cap_ct = _utc(rec["capture_utc"]).astimezone(CT)
        if cap_ct.date().isoformat() != day:
            raise SnapshotError("VINTAGE_DATE_NOT_CAPTURE_CT_DATE")
        rec["late_pull"] = cap_ct.time() > LATE_AFTER_CT
        if rec["late_pull"]:
            rec["flags"].append("LATE_BY_CLOCK_UNLABELLED")
        if m.get("evidence_state") != "verified-by-pull":
            rec["status"] = "REFUSED_MANIFEST"
            rec["refusal_reason"] = str(m.get("evidence_state") or "")[:200]
            return rec
        body = path.with_suffix(ext).read_bytes()
        got = hashlib.sha256(body).hexdigest()
        rec["raw_sha256"] = got
        want = str(m.get("sha256") or "").removeprefix("sha256:").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", want) or got != want or m.get("bytes") != len(body):
            raise SnapshotError("RAW_SHA256_MISMATCH")
        parse, tempo = PARSERS[source]
        rows = parse(body)
        if m.get("team_rows") != len(rows):
            raise SnapshotError("TEAM_ROWS_MISMATCH")
        if kind == "haslametrics":
            bind_hasla_file_date(rec, body, date.fromisoformat(day), m.get("file_as_of"), require_manifest=True)
        rec["rows"] = [{"team": r["team"], "conf": r["conf"], "adj_oe": r["adj_oe"], "adj_de": r["adj_de"],
                        "tempo": r[tempo]} for r in rows]
        rec["status"] = "CAPTURED_LATE_PULL" if rec["late_pull"] else "CAPTURED"
    except (SnapshotError, ValueError, OSError) as e:
        rec["status"] = "REFUSED_" + (str(e) if isinstance(e, SnapshotError) else type(e).__name__)
    return rec


def urllib_host(url):
    from urllib.parse import urlsplit
    try:
        return (urlsplit(str(url)).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def load(root):
    """All manifests under root, sorted by (source, vintage_date, capture_utc); flags duplicate vintages."""
    found = [read_manifest(p) for p in sorted(Path(root).rglob("manifest.json"))]
    found += [read_daily(p) for p in sorted(Path(root).rglob("*.json")) if DAILY_RE.fullmatch(p.name)]
    recs = sorted(found,
                  key=lambda r: (str(r["source"]), str(r["vintage_date"]), str(r["capture_utc"])))
    groups = {}
    for r in recs:
        groups.setdefault((r["source"], r["vintage_date"]), []).append(r)
    for g in groups.values():
        if len(g) < 2:
            continue
        pregame = [r for r in g if r["status"] == "CAPTURED"]
        for r in g:
            r["flags"].append(f"DUPLICATE_VINTAGE_{len(g)}")
        for r in pregame[1:]:
            r["status"] = "SUPERSEDED_DUPLICATE_LATER_CAPTURE"
        if pregame:
            pregame[0]["flags"].append("KEPT_EARLIEST_PREGAME_CAPTURE")
    return recs


def select(recs, source, tip_utc, freeze_utc=None):
    """Vintage usable for a game tipping at tip_utc (aware datetime).

    Same CT date: CAPTURED (not late-pull, not superseded) with capture_utc < tip.
    Otherwise the prior CT date's earliest usable capture (late-pull allowed there), with a note
    naming why the same-day vintage was not used. Nothing older; else NO_DATA.
    """
    def available(r):
        t = _utc(r["capture_utc"])
        return t < tip_utc and (freeze_utc is None or t <= freeze_utc)

    day = tip_utc.astimezone(CT).date()
    same = [r for r in recs if r["source"] == source and r["vintage_date"] == day.isoformat()]
    usable = [r for r in same if r["status"] == "CAPTURED" and available(r)]
    if usable:
        return {"status": "USED_SAME_DAY", "vintage": usable[0]}
    if not same:
        why = "NO_MANIFEST"
    elif any(r["status"] == "CAPTURED" for r in same):
        why = ("CAPTURE_AFTER_FREEZE" if freeze_utc is not None and any(
            r["status"] == "CAPTURED" and _utc(r["capture_utc"]) < tip_utc for r in same)
            else "CAPTURE_NOT_BEFORE_TIP")
    else:
        why = "+".join(sorted({"LATE_PULL_SAME_DAY" if r["status"] == "CAPTURED_LATE_PULL" else r["status"]
                               for r in same}))
    prev = (day - timedelta(days=1)).isoformat()
    prior = [r for r in recs if r["source"] == source and r["vintage_date"] == prev
             and r["status"] in ("CAPTURED", "CAPTURED_LATE_PULL") and available(r)]
    if prior:
        return {"status": "USED_PRIOR_DAY_VINTAGE", "note": "SAME_DAY_" + why, "vintage": prior[0]}
    return {"status": "NO_DATA", "note": "SAME_DAY_" + why}


def _project(rows, away, home, neutral):
    """Additive efficiency projection (home margin, total); league average from the same snapshot."""
    by = {}
    for r in rows:
        by.setdefault(norm(r["team"]), []).append(r)
    a, h = by.get(norm(away), []), by.get(norm(home), [])
    if len(a) != 1 or len(h) != 1:
        return None, "NO_TEAM_MATCH" if not a or not h else "AMBIGUOUS_TEAM_MATCH"
    a, h = a[0], h[0]
    avg = sum(r["adj_oe"] for r in rows) / len(rows)
    poss = (a["tempo"] + h["tempo"]) / 2.0
    margin = ((h["adj_oe"] - h["adj_de"]) - (a["adj_oe"] - a["adj_de"])) * poss / 100.0 + (0.0 if neutral else HCA)
    total = (h["adj_oe"] + a["adj_de"] + a["adj_oe"] + h["adj_de"] - 2 * avg) * poss / 100.0
    return {"margin": round(margin, 2), "total": round(total, 2)}, None


def cross_check(card, names, recs):
    """Per card game: Torvik and Haslametrics margin/total vs DK line and vs the runner's own number."""
    freeze = _utc(card["freeze_utc"])
    out = []
    for row in card.get("rows", []):
        gid = row["game_id"]
        away, home, tip = names[gid]
        r = {"game_id": gid, "game": f"{away} @ {home}", "tipoff_utc": tip, "neutral": row.get("neutral"),
             "runner": None, "dk": {"margin": None, "total": None}, "sources": {}, "flags": []}
        if row.get("status") == "PROJECTED":
            r["runner"] = {"margin": round(row["projection"]["margin"], 2), "total": round(row["projection"]["total"], 2)}
        for m in row.get("markets", []):
            q = m.get("quote") or {}
            if m.get("market") == "spread" and q.get("line") is not None:
                r["dk"]["margin"] = -float(q["line"])      # price_a = home; home line -3.5 => home by 3.5
            if m.get("market") == "total" and q.get("line") is not None:
                r["dk"]["total"] = float(q["line"])
        for src in PARSERS:
            pick = select(recs, src, _utc(tip), freeze)
            s = {"status": pick["status"], "note": pick.get("note")}
            v = pick.get("vintage")
            if v:
                s.update(vintage_date=v["vintage_date"], capture_utc=v["capture_utc"], raw_sha256=v["raw_sha256"],
                         late_pull=v["late_pull"], vintage_flags=list(v["flags"]))
                if "vendor_file_as_of" in v:
                    s["vendor_file_as_of"] = v["vendor_file_as_of"]
                if type(row.get("neutral")) is not bool:
                    s["status"], proj = "NO_VERIFIED_VENUE", None
                else:
                    proj, miss = _project(v["rows"], away, home, row["neutral"])
                    if miss:
                        s["status"] = miss
                if proj:
                    s.update(proj)
                    for k, lim in (("margin", FLAG_AT), ("total", TOTAL_FLAG_AT)):
                        for ref in ("dk", "runner"):
                            base = (r[ref] or {}).get(k)
                            if base is not None:
                                s[f"{k}_minus_{ref}"] = round(proj[k] - base, 2)
                                if abs(proj[k] - base) >= lim:
                                    r["flags"].append(f"{src}_{k}_vs_{ref}")
            r["sources"][src] = s
        t, h = (r["sources"][k].get("margin") for k in PARSERS)
        if t is not None and h is not None and abs(t - h) >= FLAG_AT:
            r["flags"].append("torvik_vs_hasla_margin")
        r["disagreement_flag"] = bool(r["flags"])
        out.append(r)
    return {"label": LABEL, "freeze_utc": card["freeze_utc"], "approved_stake_u": 0, "card_weight_model": 0,
            "changes_card": False, "margin_flag_at": FLAG_AT, "total_flag_at": TOTAL_FLAG_AT, "hca": HCA,
            "vintages": [{k: v for k, v in x.items() if k != "rows"} | {"row_count": len(x["rows"] or [])}
                         for x in recs], "rows": out}


def render(block):
    def f(x):
        return "—" if x is None else f"{x:+.1f}" if abs(x) < 60 else f"{x:.1f}"
    lines = ["", "## Ratings snapshot cross-check (paper, 0u, NOT the card)", "",
             "Torvik / Haslametrics owner-delivered daily snapshots; cross-check only, card weight 0.", "",
             "| Game | DK mgn | Runner mgn | Torvik mgn | Hasla mgn | DK tot | Runner tot | Torvik tot | Hasla tot | Flag |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in block["rows"]:
        t, h = (r["sources"][k] for k in PARSERS)
        ru = r["runner"] or {}
        lines.append("| " + " | ".join([r["game"], f(r["dk"]["margin"]), f(ru.get("margin")), f(t.get("margin")),
                                       f(h.get("margin")), f(r["dk"]["total"]), f(ru.get("total")), f(t.get("total")),
                                       f(h.get("total")), "FLAG" if r["disagreement_flag"] else ""]) + " |")
    states = sorted({(k, s["status"], s.get("note") or "") for r in block["rows"] for k, s in r["sources"].items()})
    lines += ["", "Source states: " + "; ".join(f"{k} {st} {n}".strip() for k, st, n in states), ""]
    return "\n".join(lines)


def write_table(recs, out):
    """Point-in-time table (one row per team per vintage) + vintage index, private and create-only."""
    folder = _private_dir(out)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["source", "vintage_date", "capture_utc", "late_pull", "status", "flags", "raw_sha256",
                "team", "conf", "adj_oe", "adj_de", "tempo"])
    for r in recs:
        for t in r["rows"] or [{}]:
            w.writerow([r["source"], r["vintage_date"], r["capture_utc"], r["late_pull"], r["status"],
                        "|".join(r["flags"]), r["raw_sha256"] or "", t.get("team", ""), t.get("conf", ""),
                        t.get("adj_oe", ""), t.get("adj_de", ""), t.get("tempo", "")])
    _write(folder / "ratings_pit.csv", buf.getvalue().encode())
    idx = [{k: v for k, v in r.items() if k != "rows"} for r in recs]
    _write(folder / "ratings_pit_index.json", (json.dumps(idx, indent=1, sort_keys=True) + "\n").encode())
    return folder


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("delivered_dir", type=Path)
    i.add_argument("--out", required=True, type=Path, help="private dir outside the repository (create-only files)")
    x = p.parse_args(argv)
    recs = load(x.delivered_dir)
    write_table(recs, x.out)
    for r in recs:
        print(r["source"], r["vintage_date"], r["capture_utc"], r["status"], "|".join(r["flags"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
