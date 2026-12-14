# Shared registry: owner-local MLB and PGA research

MLB and PGA now use the same RunRegistry claim lease, generation fencing,
private input copy, isolated child execution and read-after-restart
verification as the existing replay workers. They do not have canonical
cards and remain held at command and API ingress. A local operator must
enqueue a fully pinned sport spec and supply its matching private stage.

Run `python -m sportsedge.control_center_research_worker --root PRIVATE_ROOT
--checkout EXACT_CLEAN_CHECKOUT --stage PRIVATE_STAGE --run-id PINNED_RUN_ID`.
An accepted replay is stored under its private run ID and generation.
The registry receipt contains digests and status only. An expired worker
cannot replace another generation's receipt. Reopening a completed run
rehashes the input pins and report before acknowledging it without
re-executing the simulation.

Acceptance means that the retained research report matches its pinned
inputs, original offer identities and paper-only gates. It is not model
calibration, operator identity attestation, canonical settlement, or
provider authentication. The existing settlement entry points remain
separate; a DONE prediction is not a grade. No scheduler, command-policy
relaxation or wager operation is introduced here.
