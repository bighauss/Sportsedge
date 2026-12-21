# CBB-P1 forward window: Dec 21 2026 batch pin

Pinned at 2026-12-21T21:01:56Z, before any Dec 21 game was graded. These are SHA-256 hashes of the private RUN IT outputs. The files hold DK prices, so they stay private; only the hashes are public.

The grader (`forward_grade.py`) keeps each game's **first** freeze. A later run never replaces it. A grade counts only if the run dir's `cbb_card.json` and `challenger_cbb_p1.json` hash to the values below. A Dec 21 run not listed here is not part of the window.

| Run | Card freeze UTC | sha256 cbb_card.json | sha256 challenger_cbb_p1.json | card_sha256 (in file) | P1 games |
|---|---|---|---|---|---:|
| a3 | 2026-12-21T17:13:58.398408Z | 65374910c9edcdffab067842728f0549159d988666794484aadfba93139b0eac | d82e2713f922abfa4e1ead69f753a9bbe343c2490bf207c99578853d4f48f35a | ce72fc463d2e5f2dedb98f7472c9806e05c81f8101d34a7dba5d0d331328db5d | 39 |
| a4 | 2026-12-21T18:05:54.640542Z | 916f1ef82906651de0c7173dbea12647e3dc9ed4abaac72ef60d0e9988a0e516 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 84e01e1d7ca55b4f51fdfce7918a27fadc6538351abecbe1a0efecc6d3a8803d | 38 |
| a5 | 2026-12-21T18:11:12.196489Z | 2ba3b66908bccdf6b007dd02d9a3c78d46bfd909dfe30466fbb4cbf7ad72d045 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 126f0b6c22e2d5d0ebf0899bb5d4a387733297a2376d243fcb1f9e4a43feb5ed | 38 |
| a6 | 2026-12-21T18:11:55.181083Z | d03e8d232cef3cdef266c113d961f46877a676979ed6496c42c267bbb4109540 | de431f9a782c5a7674751bdb3bbce50da837e09b1dda4b807ee5ff7bc26df814 | 3cad571d3461df8a4e8912da94d0a705e7ce4bba0c63b9fc343c99e9b6321922 | 38 |
| b1 | 2026-12-21T20:21:32.532332Z | 4d09e144b37773a55b4af907d77ef3bff0aa37ee1cee5c0577c2ba23e09bbf60 | a5560354932712185b98511fac12d9e11d1486b0018d3b07de7f7fc6e020acac | 2e3d8cce2e0e424d33375a13816ab1652bdd51ba452047cb7989c44f3aee8285 | 31 |
| b2 | 2026-12-21T20:59:26.733328Z | 9507d34338b25d8ca8b770aac137bd32fc029fb8131bbe7c2b0da7d8d4b2aaad | 0c441dd84bcb6864b26c8222500f8e9cc2798ad17567e7a819b6262cf0f3f7e3 | 7ef753656488a3c648f7397442594b654aad82ae9fc216d0a987a38a0a980e10 | 31 |

How runs b1 and b2 relate:
- b2 re-ran the same afternoon board after the card weight change in PR #813.
- That change affects only which rows the card ranks, not P1 or frozen projections.
- Under first-freeze, b1 owns every game in b2.

The rule is unchanged (TEST_PLAN.md amendment A1):
- 150 graded games.
- Harm stop at 75 if P1 is more than +0.5 MAE worse.
- VALIDATED iff P1 − frozen total MAE ≤ −0.3; otherwise KILLED.

PAPER / 0u.
