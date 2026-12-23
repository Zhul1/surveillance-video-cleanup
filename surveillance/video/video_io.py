#!/usr/bin/env python3
"""Shared read-only video sampling helpers for the cleanup pipeline.

Several scripts (``scan_videos``, ``analyze_v21``, ``prefilter_low_motion`` and
the gallery builders) used to carry their own near-identical "sample N frames
at evenly spaced times" implementations, with subtly different resize widths
and duration clamps.  This module is the single implementation; the previous
differences are expressed as parameters (``max_width``, ``clamp``).

OpenCV and NumPy are imported lazily so that ``scan_videos.py --move-empty``
keeps working without them.
"""

from __future__ import annotations

import math
from typing import Any


def _cv2():
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required for video sampling") from exc
    return cv2, np


def sample_positions(duration: float, count: int) -> list[float]:
    """Evenly spaced seek times (seconds) with margins trimmed from both ends."""
    _, np = _cv2()
    duration = max(1.0, duration)
    margin = min(2.0, duration * 0.08)
    if count <= 1:
        return [duration / 2.0]
    start = margin
    end = max(start, duration - margin)
    return [float(value) for value in np.linspace(start, end, count)]


def sample_frames(
    path: str,
    count: int,
    *,
    max_width: int | None = None,
    clamp: float | None = 120.0,
    strict: bool = False,
) -> tuple[list[Any], float]:
    """Sample ``count`` frames from ``path`` at evenly spaced times.

    Returns ``(frames, duration_seconds)``.  Frames are BGR arrays; when
    ``max_width`` is set they are resized (aspect preserved, INTER_AREA) so
    their width does not exceed it.  ``clamp`` bounds the duration estimate
    used to derive the sample times; pass ``None`` to keep the raw estimate.
    Raises ``RuntimeError`` when the video cannot be opened.
    """
    cv2, _ = _cv2()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("cannot open video")
    try:
        frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        if strict and not (math.isfinite(frame_count) and math.isfinite(fps)
                           and frame_count >= count and fps > 0 and frame_count / fps >= 1):
            raise RuntimeError("invalid video timing or insufficient frames")
        duration = frame_count / fps if frame_count > 0 and fps > 0 else 60.0
        if clamp is not None:
            duration = max(1.0, min(duration, clamp))
        else:
            duration = max(1.0, duration)
        positions = sample_positions(duration, count)
        frames = []
        last_index = -1
        for second in positions:
            sought = cap.set(cv2.CAP_PROP_POS_MSEC, float(second) * 1000.0)
            if strict and not sought:
                raise RuntimeError("seek failed")
            ok, frame = cap.read()
            if not ok or frame is None:
                if strict:
                    raise RuntimeError("incomplete frame sampling")
                continue
            if strict:
                index = cap.get(cv2.CAP_PROP_POS_FRAMES) - 1
                if not (last_index < index and abs(second * fps - index) <= 1.5):
                    raise RuntimeError("inaccurate or repeated frame")
                last_index = index
            if max_width is not None:
                height, width = frame.shape[:2]
                if width > max_width:
                    frame = cv2.resize(
                        frame,
                        (max_width, max(1, round(height * max_width / width))),
                        interpolation=cv2.INTER_AREA,
                    )
            frames.append(frame)
        return frames, duration
    finally:
        cap.release()
