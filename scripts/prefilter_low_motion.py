#!/usr/bin/env python3
"""Compatibility entry point for surveillance.analysis.prefilter_low_motion."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from surveillance.analysis import prefilter_low_motion as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())

# Keep legacy imports and module-level patches on the same object.
sys.modules[__name__] = _implementation
