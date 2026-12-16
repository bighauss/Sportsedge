# Control Center commands

PAPER / 0u. `official_counted` is 0. `approved_stake_u` is 0. $0.
NBA and NHL are excluded. This is the one command list. It is not a second
Control Center app, UI, or scheduler.

None of these phrases emit an official card.

## The one list

| Phrase | What it does here |
| --- | --- |
| Run it | Hold. A sport is required. |
| Run it ALL | Hold. ALL is not one execution. |
| Run it NFL | Hold `DISPATCH_ON_780`. This catalog is not a second dispatcher. |
| Run it CBB | Hold `DISPATCH_ON_780`. |
| Run it CFB | Hold `DISPATCH_ON_780`. |
| Run it MLB | Hold `DISPATCH_ON_780`. |
| Run it PGA | Hold `DISPATCH_ON_780`. |
| Grade it | Hold. Grading is not wired on this branch. |
| Audit it | Hold. Audit is not wired on this branch. |
| Repair it | Hold. Repair does not edit the repo. |
| Show me the final card | Hold. There is no certified card. |
| Show me system status | Report only. Not a certification and not a card. |

Case and extra internal whitespace do not change the phrase. Anything else,
including `Run it NBA` and `Run it NHL`, is an unknown command and holds.

## Implementation head

Review the command interface on draft #780, branch
`origin/build/runit-dispatch-20261215`, file `sportsedge/runit/command.py`.
The SHA read for this catalog is `fd8389a9eaeffa5ab08cd747ea9ffdf4e4350a0c`.

This branch does not copy that dispatcher and does not edit `sportsedge/runit`.
`sportsedge/control/commands.py` only parses the list above. It does not
import or shell anything, does not write a card, and returns
`official_counted` 0 and `approved_stake_u` 0. A single-sport `Run it`
holds with `DISPATCH_ON_780`.

## The 34 branches

`docs/control_center_branch_inventory.json` is the inventory of the 34 remote
heads matching `*control-center*`, taken from
`git ls-remote --heads origin '*control-center*'`. Each row is the branch
name, the tip SHA, and the tip commit subject (`git log -1 --format=%s`).

Those 34 branches are unmerged inputs, not alternate engines. They were not
merged. The merge pause is on.
