# NFL game model R3 — advanced stats walk-forward (PAPER / 0u / NON_COUNTED)

Starts from R2 (PR #601). Adds opponent-adjusted EPA/success (pass & rush, off & def), pace (neutral sec/play), sack/pressure rates, explosive rates, special teams, wind/roof, rest/travel.

Walk-forward: refit weekly on prior games only. Tune 2023–2024; test ONCE on 2025–2026.

Data: free nflverse pbp/NGS/ftn_charting only. DVOA replaced by opp-adj EPA + success rate. Files <800 KB with sidecar (source, time, SHA-256).

No edge claimed. Full held-out numbers (incl failures) required before any use.
