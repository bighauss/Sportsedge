"""Hero World Challenge 2026 field, R1 tee sheet and format as verified from public pages.

Sources (read 2026-12-03 ~04:15 UTC / Dec 2 ~10:15 PM CT):
- PGA TOUR tee times page https://www.pgatour.com/tournaments/2026/hero-world-challenge/R2026478/tee-times
  (read via a web-search extract, not scraped; pgatour.com ToS bars automated stat download)
- GOLF.com https://golf.com/news/2026-hero-world-challenge-thursday-tee-times-round-1/ (Dec 2)
- Golf Digest viewer's guide (Nov 30), Golfweek (Dec 1)  -- all four agree on the 10 R1 pairings.
- Field / withdrawals: Golf Channel (Nov 30), Golfmagic (Nov 20, Nov 30), Field Level Media (Nov 29):
  Gary Woodland WD (knee surgery) -> Keegan Bradley; Russell Henley WD (no reason) -> Michael Brennan.
Format: 72 holes stroke play, Albany GC (par 72), Dec 3-6, 20 players, NO CUT, unofficial PGA TOUR
event (OWGR points), $5M purse. Ties for 1st -> playoff (DK outright settles on playoff winner).
"""
EVENT_ID = "R2026478"
EVENT_NAME = "Hero World Challenge 2026"
COURSE = "Albany Golf Club, New Providence, Bahamas"
PAR = 72
ROUNDS = 4
CUT = None
FIRST_TEE_UTC = "2026-12-03T15:51:00Z"   # 10:51 AM ET = 9:51 AM CT
# (R1 tee time UTC, OTIS slug, PGA TOUR player id as shown on OTIS page, display name)
FIELD = [
    ("2026-12-03T15:51:00Z", "akshay-bhatia", "56630", "Akshay Bhatia"),
    ("2026-12-03T15:51:00Z", "si-woo-kim", "37455", "Si Woo Kim"),
    ("2026-12-03T16:02:00Z", "ryan-gerard", "59018", "Ryan Gerard"),
    ("2026-12-03T16:02:00Z", "michael-brennan", "61522", "Michael Brennan"),
    ("2026-12-03T16:13:00Z", "sepp-straka", "49960", "Sepp Straka"),
    ("2026-12-03T16:13:00Z", "robert-macintyre", "52215", "Robert MacIntyre"),
    ("2026-12-03T16:24:00Z", "j-j-spaun", "39324", "J.J. Spaun"),
    ("2026-12-03T16:24:00Z", "jacob-bridgeman", "60004", "Jacob Bridgeman"),
    ("2026-12-03T16:35:00Z", "sam-burns", "47504", "Sam Burns"),
    ("2026-12-03T16:35:00Z", "chris-gotterup", "59095", "Chris Gotterup"),
    ("2026-12-03T16:46:00Z", "rickie-fowler", "32102", "Rickie Fowler"),
    ("2026-12-03T16:46:00Z", "keegan-bradley", "33141", "Keegan Bradley"),
    ("2026-12-03T16:57:00Z", "justin-thomas", "33448", "Justin Thomas"),
    ("2026-12-03T16:57:00Z", "tiger-woods", "08793", "Tiger Woods"),
    ("2026-12-03T17:08:00Z", "tom-kim", "55182", "Tom Kim"),
    ("2026-12-03T17:08:00Z", "scottie-scheffler", "46046", "Scottie Scheffler"),
    ("2026-12-03T17:19:00Z", "xander-schauffele", "48081", "Xander Schauffele"),
    ("2026-12-03T17:19:00Z", "matt-fitzpatrick", "40098", "Matt Fitzpatrick"),
    ("2026-12-03T17:30:00Z", "cameron-young", "57366", "Cameron Young"),
    ("2026-12-03T17:30:00Z", "hideki-matsuyama", "32839", "Hideki Matsuyama"),
]
assert len(FIELD) == 20 and len({f[1] for f in FIELD}) == 20
