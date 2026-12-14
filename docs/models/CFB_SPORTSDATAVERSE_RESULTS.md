# SportsDataverse results → CFB research ratings

This credential-free adapter reads the published `espn_cfb_schedules`
season CSV and the matching season's `cfb_team_group_seasons` CSV from the
`cfb_groups` release. Data: SportsDataverse (sportsdataverse.org),
CC BY 4.0 for the producer's contribution. See the [game producer and
license](https://github.com/sportsdataverse/cfbfastR-cfb-data) and the
[season-specific affiliation data](https://github.com/sportsdataverse/sdv-reference-data).
Respect upstream rights; do not redistribute raw private run artifacts.

Pin the reviewed source manifest, exact release asset SHA-256 digests,
season and actual acquisition observations for both files. Keep ESPN
IDs namespaced; they are not automatically CFBD IDs. Admit only exact
ESPN team IDs matched to unambiguous season affiliations published as
FBS with sources in agreement. Both teams must qualify. Verify final
status, integer scores, stated winner, explicit neutral flag and
postgame timing. Duplicate game IDs and ambiguous same-time matchups
are held, along with every other ineligible input row.

The normalized manifest and payload maps feed the existing CFB as-of
trainer. The availability bound is the later observed source date,
not kickoff, season date or when the score first appeared online.
A retrospective fit from a season downloaded today cannot be used as
a past forecast or measure of accuracy. Results can train future
candidate runs. This adapter does not supply possession data, drives,
pregame features, odds or an independent finals feed. No promotion,
no card and no changes to the frozen model. Raw source review and
historical point-in-time acceptance remain separate.
