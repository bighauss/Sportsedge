# Private MLB research settlement

`grade_mlb_replay` settles one explicitly bound game from a private report
created by `run_mlb_research`. Supply the exact run spec, original private
stage, replay and output directories, and the report digest returned by
intake. These directories must be outside the checkout and owner-only.

Supply a digest-bound operator crosswalk tying the run ID and native game
ID, away/home teams and first pitch to the exact ESPN event/team IDs and
StatsAPI gamePk/team IDs. The crosswalk's declared clock must be no later
than the model cutoff. Supply retained ESPN summary and MLB StatsAPI
feed/live bytes with their hashes and post-start local observation times.
The adapter checks both identities, finals and relevant period scores,
rechecks the report against every original quote-side identity, and
reuses the native game grader. Props lack a governed player crosswalk and
are held; F5 run lines are also unsupported. No quote-bearing receipt is
returned to the caller.

Identical evidence creates one immutable, owner-only receipt, including
when submitted concurrently; changed timestamps alone do not create a new
grade ID. Corrected source bytes can produce a different candidate. This is
not a canonical revision selector. Local timestamps and hashes attest
consistency, not who created the evidence or when providers published it.
No network calls, counted settlement, card, or universal command admission.
