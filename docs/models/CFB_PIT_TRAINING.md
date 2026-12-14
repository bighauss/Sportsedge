# CFB point-in-time result training

The research loader `models.cfb.cfb_pit_training.snapshot` takes the bytes
and approved hash of a manifest, a map of exact normalized result bytes
keyed by SHA-256, and a required UTC fitting cutoff. It consumes the
evidence registry's reviewed result status, but does not trust a label
alone: it rechecks the manifest and result digests, matches exact season,
event ID, home/away IDs, kickoff and neutral-site flag, requires a valid
modern final, and admits only results observed strictly before the fit.
Same-instant results and caller-declared holdout events are explicitly
held. An observation-only record never gets an earlier publication claim.

Use one canonical event and team crosswalk when normalizing verified
finals. A supplied reviewed label and SHA pin **cannot** authenticate an
issuer, prove the reviewed raw source bytes or prove its original clock.
Admit production research inputs only after an upstream source review.
Keep evidence ZIPs and private manifests with the user; do not upload
them to source control. Result payload schema is the exact scheduled
game object plus status and two integer team scores. Old ruleset ties
are deliberately not admitted to this modern slice.

`fit_ratings` calls the existing `engine/sportsedge_ratings_v0_2.py`
opponent-adjusted ridge engine on exactly the admitted rows, with no
sportsbook fields or unverified priors. It defaults to at least 50
games as a data-sufficiency guard, not a validation threshold. This
version fits result-level offensive/defensive point strength, **not**
drive efficiency or tempo. Freeze the manifest and holdouts before
accuracy testing. Next connect the separately timestamped CFBD advanced
and drive observations, then compare chronologically on a sufficient
reviewed sample. No changes to any sports cards,
frozen CFB forecast, existing preregistration, or production routes.
