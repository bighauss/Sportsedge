# Control Center — inactive metadata registry (first slice)

## TASK / PLAN
Build one shared local registry for the five active sports, separate from
pricing. Reuse existing `docs/RUN_IT_AGENT.md` and the authorized private
execution path; do not change `tools/run_it_bridge.py`, models, roster inputs,
quote files or release rules. No new service, package, AI API, telemetry or CI
workflow. Python standard library SQLite only.

The caller must resolve the canonical commit, model digest, DK snapshot digest,
remaining private input manifest digest (including cutoff/config/availability),
and exact UTC cutoff **before** submission. Two requests using these same
immutable pins converge on the same run ID, regardless of caller alias.
"Run it" expands to NFL, CBB, CFB, MLB and PGA; every sport requires a pinned
spec, and missing or duplicate specs abort the entire submission. Different
snapshots/cutoffs/models intentionally generate new IDs.

## Local API (synthetic example)
Run from a checkout on a POSIX machine. Create an owner-only directory outside
the repository; never copy the database to GitHub, Jetpost, shared fixtures or
ordinary hosted logs.

```python
from pathlib import Path
from sportsedge.control_center import RunRegistry, RunSpec

# Illustrative digest strings only; not real data or evidence.
root = Path.home() / ".sportsedge-private"
root.mkdir(mode=0o700, exist_ok=True)
registry = RunRegistry(root)
spec = RunSpec("NFL", "a"*40, "b"*64, "c"*64, "d"*64,
               "2026-12-13T23:00:00Z")
run_id, = registry.submit("run it NFL", [spec])
assert registry.submit("sportsedge run nfl", [spec]) == (run_id,)
claim = registry.claim_next("worker-a", 60)
# No actual model execution or publication here.
if claim is not None:
    registry.quarantine(claim, "NO_DATA")
```

The queue states are QUEUED → CLAIMED → DONE or QUARANTINED. An expired claim
may be recovered; every claim receives a new fencing generation. A stale or
expired worker cannot complete the run. DONE records one digest once.
This does not provide exactly-once *external* side effects: a timed-out worker
could still be running, so the future adapter must use isolated per-attempt
directories and publish only the accepted digest after independent audit.
Quarantine is terminal for this pinned spec and cannot be overridden here.

## VERIFY / REVIEW
Run `python -m unittest discover -s tests -p test_control_center.py -v`.
Requirements: duplicate/concurrent submission produces one ID; two concurrent
claims produce one winner; expired generations cannot finalize; invalid pins
and incomplete all-sport requests fail; only the first terminal receipt is
accepted; store denies group/other-readable paths. These are synthetic tests,
not source authenticity or model release evidence.

## CHECKPOINT / next dependencies
- Core: add an authorized shared command transport on top of the registry;
  agents on different machines cannot coordinate through separate SQLite files.
- Integration: pin private snapshots and invoke existing governed sport
  runners (including grading). Verify original bytes and complete market
  dispositions, not just supplied hashes. No quotes/cards in public messages.
- QA: independently verify exact-head tests, concurrent/process recovery,
  clock failure, bounded retries, private directory assumptions and artifact
  promotion. A claim or DONE receipt is never evidence of betting eligibility.
- Supervisor: evaluation of legitimate renewable free providers/local
  llama.cpp; deny by default and keep credentials outside agent state.
- Dashboard: read sanitized status only after transport/auth is verified.

## BLOCKED
No always-on host, remote authentication or private execution adapter is
provided by this slice. Local SQLite does not make existing chat agents
connected. No production wagering or frozen-model promotion; preserve
`RISK_POLICY.md` and issue #10. Exact-head CI and independent review required
before merge. If the open-PR cap is reached, retain the isolated branch and
do not open a new PR or close unrelated ones without authority.

### Expired worker retry limit

During a queue poll, after three claim generations expire, that run is
quarantined with `LEASE_RETRY_LIMIT` and the next eligible run can proceed.
This uses the existing persistent fencing generation, so it survives a
restart and does not require a new SQLite schema. A valid third claim can
still complete before its lease expires. Resubmitting the same pinned
command does not create a new run or reset the retry count.

### Shared local command ingress

All future agent adapters call the same authenticated service around
`sportsedge.control_center_command.submit_command`. This initial implementation
is a local trusted interface; do not expose it over the network.

```sh
python -m sportsedge.control_center_command --root PRIVATE_RUN_ROOT "Run it NFL"
```

The owner-managed, 0600 `approved-paper-runs.json` lives beside the SQLite
registry and must never contain odds or keys. It has schema 1, mode
`PAPER_REPLAY_ONLY`, and a `sports` mapping from sport to the five existing
RunSpec pin fields (commit, model, board snapshot, input manifest, UTC cutoff).
Install catalog snapshots by private atomic replacement. A caller supplies
only the approved command, not a provider name or model/odds overrides. A
single catalog read resolves the run; SQLite deduplicates equal pins under
concurrency and restart. A new approved snapshot generates a new run.

The response includes run IDs and registry states only. DONE runs are
reverified before returning success. Consumers retrieving an artifact must
reverify it at retrieval time as well.
The current ingress queues only a pinned NFL paper replay. CBB/CFB are
explicitly held for native workers; MLB/PGA are held without canonical cards.
Run-all will not silently enqueue a partial slate. Cross-agent transport,
live dispatch and artifact delivery are not enabled by this interface.

### Loopback command API (not a public deployment)

`python -m sportsedge.control_center_api --root PRIVATE_RUN_ROOT --port 8178`
binds only to `127.0.0.1`. The operator provisions a separate owner-only,
0600 `command-api.token` containing a high-entropy URL-safe token (for example,
generate it locally with Python's `secrets.token_urlsafe(32)` without sending
it to chat, logs, or GitHub). Rotate the file and restart to rotate access.

`POST /v1/commands` accepts exactly a JSON object with one `command` string
and a single `Authorization: Bearer <token>` header. It delegates to the
existing shared ingress, returning metadata only. The service caps body
size, concurrent connections, and accepted request rate. It rejects browser
origins, non-loopback Host headers, transfer encoding, and unknown routes.
It does not serve artifacts, accept model overrides, or launch jobs.

Explicit agent mode is `python -m sportsedge.control_center_api --root PRIVATE_RUN_ROOT --agent-auth`.
It uses the owner-only 0600 `command-api-agents.json` under the same private root.
Schema 1 maps each distinct agent name to a SHA-256 digest of its own randomly
generated 256-bit bearer token, an allowed sport list, and permissions
(`submit`, `capabilities`, or both). Store only digests in the catalog.
Provision the corresponding tokens through an approved private credential
store, never through GitHub, logs, or chat. Tests use synthetic identities.

Update the catalog by atomically replacing it with another owner-only file.
The service reloads it for each request: removing one agent or changing its
digest revokes the old token for future authentication without restarting or
cancelling an already accepted canonical run. Missing or invalid catalogs
never fall back to the legacy owner token in agent mode. Authorization
happens before queue submission; a request spanning an unauthorized sport
cannot partially enqueue. A completed command reports only checked SHA-256
fingerprints, not card bytes or download links.

Use the same private registry and canonical worker. Keep the port on loopback;
do not forward it to the internet. Real remote agent onboarding still requires
an approved authenticated connection to this backend and a separate owner-bound
private delivery adapter. Do not pass caller-supplied recipient IDs, raw cards,
or private odds through the public queue or command API.

### Five-sport capability view

The authenticated loopback `GET /v1/capabilities` route returns static,
metadata-only integration maturity and the same hold reasons as command
admission. It never queues a job, checks private odds, or reads input files.
This is not live health or a model-accuracy claim. NFL has a retained-data
replay and one archived full-game settlement demonstration; CBB has an
unmocked synthetic chain but still needs authorized CBBD input. CFB has
synthetic dome and pinned-forecast outdoor replays; MLB and PGA have no canonical card. All five are
disabled for unattended live operation, and run-all is not partially admitted.

### Recovering an exhausted replay lease

Resubmitting the same pins after three expired claims returns
`HELD / LEASE_RETRY_LIMIT`, with the run ID and generation. It does not
requeue the run. After resolving the local worker issue, the registry owner
can explicitly open another three-claim window:

```shell
python -m sportsedge.control_center_command --root PRIVATE_RUN_ROOT \
  --retry-expired RUN_ID --expected-generation GENERATION
```

This local CLI operation is not an HTTP command. It atomically records the
retry in the private registry, preserves the fencing generation and retained
attempts, and refuses stale generations, active/accepted runs, and evidence
quarantines. It does not authorize live execution or retry external effects.
