"""CBB name for the shared second-source check (models/common/second_source.py)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from second_source import WINDOW, confirm, espn_events  # noqa: E402,F401
