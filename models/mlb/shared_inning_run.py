"""Opt-in native MLB RUN IT source -> shared player/inning simulation dry run.

No bookmaker data used as simulation features. No historical source backfill.
Output is a research JSON census; does not call legacy RUN IT card/pricing.
Usage: python -m models.mlb.shared_inning_run models/mlb/sample_inputs --draws 128 --summary
"""
import argparse
import json

from models.mlb import sportsedge_mlb_model as native
from models.mlb.mlb_weather_receipts import apply_weather_reports
from models.mlb.shared_inning_sim import run_research


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", help="existing native MLB CSV input directory")
    parser.add_argument("--draws", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--summary", action="store_true", help="omit individual price/selection rows")
    parser.add_argument("--weather", help="JSON {game_id: open_meteo_pit pregame receipt}; fills blank temp_f/wind_mph")
    parser.add_argument("--asof-utc", help="decision time; required with --weather")
    args = parser.parse_args(argv)
    inp, wx_notes = args.inputs, []
    if args.weather:
        if not args.asof_utc:
            parser.error("--asof-utc is required with --weather")
        with open(args.weather) as fh:
            reports = json.load(fh)
        inp = native.load_inputs(args.inputs)
        inp["games"], wx_notes = apply_weather_reports(inp["games"], reports, args.asof_utc)
    report = run_research(inp, draws=args.draws, seed=args.seed)
    if args.weather:
        report["weather_notes"] = wx_notes
    if args.summary:
        for g in report["games"]:
            g.pop("offers", None)
    print(json.dumps(report,sort_keys=True,allow_nan=False))
    return 0 if all(g["status"] == "SIMULATED_RESEARCH" for g in report["games"]) and report["games"] else 2


if __name__=="__main__":
    raise SystemExit(main())
