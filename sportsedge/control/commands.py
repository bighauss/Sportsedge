"""Control Center phrase catalog. Not a parser and not a dispatcher.

PAPER / 0u. There is one parser, sportsedge.runit.command on draft #780.
This module does not parse, execute, import, or shell anything, and it
does not write a card. official_counted and approved_stake_u stay 0.
NBA and NHL are not commands.
"""

PHRASES = (
    "run it",
    "run it all",
    "run it nfl",
    "run it cbb",
    "run it cfb",
    "run it mlb",
    "run it pga",
    "grade it",
    "audit it",
    "repair it",
    "show me the final card",
    "show me system status",
)

# Name of the only parser. Not an import and not a second implementation.
IMPLEMENTATION = "sportsedge.runit.command"
