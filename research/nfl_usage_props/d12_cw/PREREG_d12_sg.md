# PREREG U1-SG: recent-snap gate challenger for D12 (PAPER / 0u)

This file was committed before computing anything. It tests a materially different hypothesis from U1-CW, which was rejected.

**Hypothesis.** When a player's most recent game shows a much smaller role, the old usage history overstates him. Here, "much smaller" means his offensive snap share in that game is below 0.6 times his exponentially weighted snap share.

**Challenger U1-SG.** U1-SG uses the same frozen `params.json`. If the player's last-game snap share `s_last` and his EW snap share `s_ew` both exist, and `s_last < 0.6 * s_ew`, then his projected targets, carries, attempts, RZ carries and RZ targets, and every quantity derived from them, are multiplied by `max(s_last / s_ew, 0.25)`. Otherwise his projection is unchanged. The cut points 0.6 and 0.25 are fixed here and are not tuned.

**Test.** The test uses the same population, window, primary metric, bootstrap and pass rule as `PREREG_d12_cw.md`, including the recorded load deviation (loaded at 2026-12-19T23:59Z; scored window is 2025 plus 2026 weeks 1–14). It also reports, as a secondary, the gated subset where the rule fires.
