# CFB historical evidence registry

Use `models.cfb.cfb_evidence_registry.census(games, evidence)` before
feeding private historical material into a training or evaluation run.
It returns season-level known-game counts and per-dataset eligible,
missing and held counts, source-review labels, clock/identity hold
reasons and separate eligibility by purpose. No result or quote values
are written or graded. This registry is independent of tonight's run
registry and cannot authorize a live run.

## Input and recovery rules

* Supply a canonical event universe with season, exact event ID and
  kickoff UTC. Supply freeze UTC only when supported by evidence.
  Explicitly declare `complete_seasons` only from verified schedule
  coverage. Otherwise these are counts within the known universe, not
  rates for all FBS games. Unbound artifacts never expand that universe.
* Search private DK capture archives/original screenshots, Drive reports,
  exact-head workflow artifacts and run manifests, retained CFBD/SP+
  sources and independent final evidence. Treat rendered boards, old
  development versions, expired artifacts and source-time-unknown files
  as leads, not admitted evidence. Preserve them without overwriting.
* Each event × dataset may have one selected receipt candidate, with a
  source label, SHA-256 of that original or exact reviewed evidence
  manifest, event identity-review flag and source-review status. Multiple
  selections are held as ambiguous. The registry does not reauthenticate
  the reviewed source or read the original bytes. Owners or upstream
  adapters must verify hashes and issuer identity before declaring
  `REVIEWED_ORIGINAL`. This is not a source-attestation service.
* Pregame proof requires published ≤ observed ≤ verified freeze < kickoff.
  Exact modeled versions are mandatory for forecast evidence; the
  four-way benchmark also requires the pinned CFB model and a complete
  original DK board. DK pricing evaluation needs exact known paired
  quotes, not assumed 50/50 probabilities.
* A verified final/drive observation after kickoff can use an
  observation upper bound if true publication time is missing. That is
  not a new publication stamp: downstream fitting must never use those
  rows in a forecast earlier than this retained observation.
* Results, pregame features, forecasts, player/drives, injury and weather
  evidence do not depend on DK odds. A result-only cohort can support
  training, and a forecast+final cohort can support score accuracy.
  Market accuracy and the complete-board benchmark are separate gates.

The first archive sweep found a retrospective 2015–24 finals extract,
a November chronological development report, time-stamped rendered
pregame board reports, and a retained CFB bias workflow artifact. A
retrospective finals extract needs row-level identity and observation
admission; older reports do not establish the current frozen version.
The bias workflow uploads research on CFBD consensus rather than original
two-sided DraftKings boards; it is not the four-way comparison. No
season-wide completeness claim follows from these finds.
