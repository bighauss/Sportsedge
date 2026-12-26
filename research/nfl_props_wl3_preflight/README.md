# WL3 pregame identity check • PAPER / 0u
Run privately from this directory with Python 3.12. Use one regular-season game per run and restrict the evaluator to the same game. Obtain the actual capture times and kickoff from your verified pregame evidence. Never substitute upload time. Set shell variables to private paths and timezone-aware ISO timestamps.

    python -m unittest
    python wl3_preflight.py --games "$GAMES" --games-utc "$GAMES_CAPTURE" --game "$GAME_ID" --starters "$STARTERS" --starters-utc "$STARTERS_CAPTURE" --outs "$OUTS" --outs-utc "$OUTS_CAPTURE" --asof-utc "$ASOF" --kickoff-utc "$KICKOFF"

Use the exact frozen games.csv and team-keyed JSON files intended for evaluation. Omit both flags for absent optional files. Missing starter overrides use scheduled starters. Missing inactive lists mean unknown coverage. A failed check means hold the game and resolve the conflict from original evidence. Never infer a replacement. Retain hashes and verify them again before use. Do not change the frozen research protocol or selectively discard failed games.

This standalone script is not invoked by WL3. It checks consistency, not authenticity, roster membership, true kickoff, or odds eligibility. No official model changes or live data. Follow the frozen preregistration for all scoring.
