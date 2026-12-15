# Private PGA candidate settlement

`grade_pga_replay` grades a pinned PGA research replay with two supplied
final leaderboard normalizations. It rechecks the original stage,
the exact report and each original offer, including prices and original
holds. It does not call a result provider or rerun the forecasts.

Supply the exact run spec, private stage/replay/grade directories, report
digest and a digest-bound pre-freeze operator crosswalk. The crosswalk
binds the run/event/start time to two separately named source event IDs
and each canonical player to one provider-native ID per source. Both
normalized finals must declare a complete stroke-play field, final time,
and full scheduled rounds, retain each field member exactly once, and
agree on every player's finishing strokes or explicit disposition
(`CUT`, `WD`, `DQ`, `DNS`). For this full 18-hole-round format, a finishing
total must be at least 18 strokes per scheduled round. Observations must be after the start, no
earlier than the declared final, and no later than the grade call.

An uncontested minimum score can grade outrights. Top placements crossing
a tied payout boundary hold; ties at the best score hold the tied players'
outrights rather than infer a playoff winner. Withdrawals, disqualifications
and nonstarts hold. The existing replay's unsupported offers stay held.
The grader never calculates a DK dead-heat payout or assumes a sportsbook
void rule.

Identical evidence returns one immutable receipt; report and evidence
digests identify the candidate, and observation-time changes alone
cannot generate another. Corrected results may form a new candidate;
there is no canonical revision selector. These are operator-normalized
inputs, not independently authenticated provider payloads. Distinct
labels cannot prove independent acquisition, upstream completeness or
publication time. Provider-native ingestion, authorized evidence, course
and tournament format exceptions, and live activation remain separate.
