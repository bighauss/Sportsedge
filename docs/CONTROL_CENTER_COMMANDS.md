# Control Center commands

PAPER / 0u. `official_counted` is 0. `approved_stake_u` is 0. $0.
NBA and NHL are excluded. This is the phrase list. It is not a second
Control Center app, UI, scheduler, or command parser.

None of these phrases emit an official card. This file does not decide
what they do. Draft #780 does.

## The one list

| Phrase | Where it is recognized |
| --- | --- |
| Run it | `sportsedge/runit/command.py` on draft #780 |
| Run it ALL | Same parser. ALL is not one execution. |
| Run it NFL | Same parser. |
| Run it CBB | Same parser. |
| Run it CFB | Same parser. |
| Run it MLB | Same parser. |
| Run it PGA | Same parser. |
| Grade it | Same parser. |
| Audit it | Same parser. |
| Repair it | Same parser. Repair does not edit the repo. |
| Show me the final card | Same parser. |
| Show me system status | Same parser. A status report is not a certification. |

Case and extra internal whitespace are the parser's concern, not this
catalog's. `Run it NBA` and `Run it NHL` are not in the list.

## One parser

The only implementation is draft #780, branch
`build/runit-dispatch-20261215`, file `sportsedge/runit/command.py`.
`sportsedge/control/commands.py` stores the phrase tuple and the name
`sportsedge.runit.command`. It does not define `parse` or `execute`, and
it does not import or shell that module. Do not keep a second copy here.
The #780 head moves; this catalog does not pin one.

## The 34 branches

`docs/control_center_branch_inventory.json` is the inventory of the 34 remote
heads matching `*control-center*`, taken from
`git ls-remote --heads origin '*control-center*'`. Each row is the branch
name, the tip SHA, and the tip commit subject (`git log -1 --format=%s`).

Those 34 branches are unmerged inputs, not alternate engines. They were not
merged. The merge pause is on.

## Consolidation recommendation

`docs/control_center_consolidation.json` compares those 34 tips with
`git merge-base --is-ancestor`. Where one tip contains the others, that
tip is `keep` and the contained tips are redundant ancestors. Tips that
are not ancestors of each other stay separate unmerged inputs.

The keep set is a recommendation, not a merge. No branch was merged and
no remote branch was deleted.

