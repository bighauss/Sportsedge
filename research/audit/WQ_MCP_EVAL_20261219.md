# WalrusQuant `sports-leader-mcp` evaluation, Dec 19 2026. Verdict: **DO NOT ADOPT**
Done under the owner's conditional approval. The server was evaluated in an isolated scratch directory and was **never registered as an MCP server for any agent**. No credentials, private DK odds or model inputs went near it.

| check | finding |
|---|---|
| Source | `github.com/WalrusQuant/sports-leader-mcp` @ `98b704d5a0c4f21ea09adb4307dd722bef6581f3` (2026-12-13), v0.10.1, TypeScript |
| License | MIT |
| Cost | **$0**: keyless, npm packages, no hosting required (stdio mode). No paid API, subscription or GitHub spend |
| Install | `npm ci --ignore-scripts`. 249 MB of node_modules, since deleted after the test |
| Tests | Its own suite runs offline on fixtures: **167/167 pass** |
| Security | `npm audit --omit=dev`: **6 vulnerabilities (1 critical, 3 high)**. These are `proxy-addr` (IP spoofing), `body-parser`/`qs` (DoS), `hono`/`@hono/node-server`, and `zod` (memory). They mostly affect its HTTP mode (express) |
| Data hosts | ESPN `site.api.espn.com`, which **duplicates our existing ESPN integration**. Also ESPN `sports.core.api.espn.com`, `now.core.api.espn.com` and `cdn.espn.com`, which are undocumented and not allowlisted. Plus GitHub Release Parquet (`sportsleader-data`) |
| Odds | From the ESPN core API (not rendered DK pages), from **Kalshi** (NOT_PERMITTED) and from **Polymarket** (not permitted) |

## Value beyond what we already have
- Scores, schedules, injuries and rosters: duplicates our ESPN site API, nflverse, CFBD and CBBD.
- Odds: breaks the DK-rendered-pages-only rule and the Kalshi/Polymarket rulings.
- Historical Parquet for CFB/CBB "as those seasons are published": CFBD/CBBD already cover this with provider-native IDs and better provenance.
- **No measurable value was found that does not duplicate existing infrastructure.**

## If ever reconsidered
It would need its own preregistered data-value test, with the market and odds tools disabled, stdio only, and the dependency vulnerabilities fixed upstream.
