#!/usr/bin/env python3
"""Compatibility entry point for surveillance.video.video_io."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from surveillance.video import video_io as _implementation

# Keep legacy imports and module-level patches on the same object.
sys.modules[__name__] = _implementation
