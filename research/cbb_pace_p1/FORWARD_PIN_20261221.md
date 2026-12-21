# CBB-P1 forward window: Dec 21 2026 batch record

First pinned at 2026-12-21T21:01Z and corrected the same day after an independent review, **before any Dec 21 game was graded** (0 of 150). Some games may have tipped before the pin, so it shows "before grading", not "before tip". Each forecast's own freeze time is checked against tip-off by the grader.

These are SHA-256 hashes of the private RUN IT outputs. The files hold DK prices, so only the hashes are public.

| Run | Card freeze UTC | sha256 cbb_card.json | sha256 challenger_cbb_p1.json | card_sha256 (in file) | P1 games | Games owned |
|---|---|---|---|---|---:|---:|
| u1 | 2026-12-21T17:41:37.982912Z | 8b28fad5b4fe3cd9bc3a46c11e86926fe308e13a09c252ac9a7e74022a0dbb3e | 63ed75ffa25fd80dca612799fa534fbf01d30f22714e64fa8da0a3144a4bea51 | 6c889a0dfa5162c40c6730c5a7b6194f672437566a15908faaa73444a042421b | 1 | 1 |
| a4 | 2026-12-21T18:05:54.640542Z | 916f1ef82906651de0c7173dbea12647e3dc9ed4abaac72ef60d0e9988a0e516 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 84e01e1d7ca55b4f51fdfce7918a27fadc6538351abecbe1a0efecc6d3a8803d | 38 | 38 |
| a5 | 2026-12-21T18:11:12.196489Z | 2ba3b66908bccdf6b007dd02d9a3c78d46bfd909dfe30466fbb4cbf7ad72d045 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 126f0b6c22e2d5d0ebf0899bb5d4a387733297a2376d243fcb1f9e4a43feb5ed | 38 | 0 |
| a6 | 2026-12-21T18:11:55.181083Z | d03e8d232cef3cdef266c113d961f46877a676979ed6496c42c267bbb4109540 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 3cad571d3461df8a4e8912da94d0a705e7ce4bba0c63b9fc343c99e9b6321922 | 38 | 0 |
| b1 | 2026-12-21T20:21:32.532332Z | 4d09e144b37773a55b4af907d77ef3bff0aa37ee1cee5c0577c2ba23e09bbf60 | a5560354932712185b98511fac12d9e11d1486b0018d3b07de7f7fc6e020acac | 2e3d8cce2e0e424d33375a13816ab1652bdd51ba452047cb7989c44f3aee8285 | 31 | 0 |
| b2 | 2026-12-21T20:59:26.733328Z | 9507d34338b25d8ca8b770aac137bd32fc029fb8131bbe7c2b0da7d8d4b2aaad | 0c441dd84bcb6864b26c8222500f8e9cc2798ad17567e7a819b6262cf0f3f7e3 | 7ef753656488a3c648f7397442594b654aad82ae9fc216d0a987a38a0a980e10 | 31 | 0 |

**Who owns a game:** the earliest eligible run that holds a P1 forecast for it (TEST_PLAN.md amendment A2). `forward_grade.py` run on these files gives 47 projected games: 39 gradable (38 from a4, 1 from u1) and 8 with no P1 forecast in any run. "P1 games" counts games with a P1 forecast; "Games owned" counts gradable games.

**Excluded: run a3** (freeze 17:13:58Z, 39 games). It ran 26 seconds before commit `60060cd` (17:14:24Z), which fixed P1's SDs. TEST_PLAN.md opens the window at that commit, so a3 cannot count. `forward_grade.py` now enforces this (`WINDOW_OPEN`). The first version of this record listed a3 by mistake and left out u1. Two earlier runs that day have no P1 sidecar.

**What is enforced:** the grader checks the window start, which run owns each game, freeze before tip, and that each sidecar matches its card. It does **not** read this table; compare the hashes by hand when grading the Dec 21 batch.

The pass rule is unchanged (TEST_PLAN.md, amendment A1): 150 graded games; harm stop at 75 if P1 is more than 0.5 MAE worse; VALIDATED only if P1 minus frozen total MAE is −0.3 or lower, otherwise KILLED. PAPER / 0u.
