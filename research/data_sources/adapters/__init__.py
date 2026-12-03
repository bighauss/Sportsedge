"""Small loaders for free model-input sources.  Every loader returns a tidy
pandas DataFrame plus explicit as-of handling:

* ``available_at_utc`` - when the row was knowable, if the source says so (NaT if not)
* ``asof_basis``      - how ``available_at_utc`` was derived ("source_timestamp",
  "scheduled_start_assumed", "none")
Columns that are post-game, end-of-season, or derived from excluded sources are
dropped at load (listed in each module's DROP / EXCLUDED constants).  Raw data
lives under $DATA_SOURCES_ROOT (outside the repo).  PAPER / 0u / NON_COUNTED."""
