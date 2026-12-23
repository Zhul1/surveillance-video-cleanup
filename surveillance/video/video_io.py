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
from dataclasses import dataclass
from typing import Any, Sequence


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


@dataclass(frozen=True)
class SampleReport:
    duration: float
    requested_positions: list[float]
    read_positions: list[float]
    frames_read: int
    read_success_rate: float
    mode: str


def _resize_frame(cv2_mod: Any, frame: Any, max_width: int | None) -> Any:
    if max_width is None:
        return frame
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame
    return cv2_mod.resize(
        frame,
        (max_width, max(1, round(height * max_width / width))),
        interpolation=cv2_mod.INTER_AREA,
    )


def sample_frames_with_report(
    path: str,
    positions: Sequence[float] | None = None,
    *,
    count: int = 4,
    max_width: int | None = None,
    clamp: float | None = None,
    strict: bool = False,
    mode: str = "seek",
) -> tuple[list[Any], SampleReport]:
    """Sample frames at explicit or evenly spaced positions and return a SampleReport.

    ``mode`` can be ``'seek'`` (random access via POS_MSEC) or ``'sequential'``
    (single forward pass matching target frame indices without backwards seeks).
    """
    if mode not in ("seek", "sequential"):
        raise ValueError("mode must be 'seek' or 'sequential'")
    cv2, _ = _cv2()
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("cannot open video")
    try:
        frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        if strict and not (
            math.isfinite(frame_count)
            and math.isfinite(fps)
            and frame_count >= (len(positions) if positions is not None else count)
            and fps > 0
            and frame_count / fps >= 1
        ):
            raise RuntimeError("invalid video timing or insufficient frames")
        raw_duration = frame_count / fps if frame_count > 0 and fps > 0 else 60.0
        duration = max(1.0, min(raw_duration, clamp)) if clamp is not None else max(1.0, raw_duration)
        req = list(positions) if positions is not None else sample_positions(duration, count)

        frames: list[Any] = []
        read_positions: list[float] = []
        if mode == "seek":
            last_index = -1
            for second in req:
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
                frames.append(_resize_frame(cv2, frame, max_width))
                read_positions.append(float(second))
        else:
            target_indices = sorted(
                (min(max(0, int(round(sec * fps))), max(0, int(frame_count) - 1)), float(sec))
                for sec in req
            )
            pos_cursor = 0
            frame_idx = 0
            while pos_cursor < len(target_indices):
                ok, frame = cap.read()
                if not ok or frame is None:
                    if strict:
                        raise RuntimeError("incomplete frame sampling")
                    break
                while pos_cursor < len(target_indices) and target_indices[pos_cursor][0] <= frame_idx:
                    frames.append(_resize_frame(cv2, frame, max_width))
                    read_positions.append(target_indices[pos_cursor][1])
                    pos_cursor += 1
                frame_idx += 1

        rate = (len(frames) / len(req)) if req else 1.0
        report = SampleReport(
            duration=duration,
            requested_positions=[float(p) for p in req],
            read_positions=read_positions,
            frames_read=len(frames),
            read_success_rate=rate,
            mode=mode,
        )
        return frames, report
    finally:
        cap.release()


class TaskFrameCache:
    """In-task shared frame and thumbnail cache to avoid redundant video decoding (PERF-01).

    Supports coarse-to-fine sampling: first sample ``coarse_count`` frames; if
    refinement is needed, only sample the missing ``refine_count`` positions and
    merge them in chronological order.
    """

    def __init__(self, *, mode: str = "seek") -> None:
        self.mode = mode
        self._entries: dict[str, dict[float, Any]] = {}
        self._reports: dict[str, SampleReport] = {}
        self.decode_opens: int = 0

    def get_frames(
        self,
        path: str,
        *,
        count: int,
        max_width: int | None = None,
        strict: bool = False,
    ) -> tuple[list[Any], SampleReport]:
        key = f"{path}::{max_width}"
        cached = self._entries.setdefault(key, {})
        prev_report = self._reports.get(key)

        if prev_report is not None and len(cached) >= count:
            ordered_pos = sorted(cached.keys())[:count]
            return [cached[p] for p in ordered_pos], prev_report

        if prev_report is None:
            self.decode_opens += 1
            frames, report = sample_frames_with_report(
                path, count=count, max_width=max_width, strict=strict, mode=self.mode
            )
            for pos, frame in zip(report.read_positions, frames):
                cached[round(pos, 4)] = frame
            self._reports[key] = report
            return frames, report

        # Coarse-to-fine: only decode missing target positions
        target_positions = sample_positions(prev_report.duration, count)
        missing = [p for p in target_positions if round(p, 4) not in cached]
        if missing:
            self.decode_opens += 1
            new_frames, new_report = sample_frames_with_report(
                path, positions=missing, max_width=max_width, strict=strict, mode=self.mode
            )
            for pos, frame in zip(new_report.read_positions, new_frames):
                cached[round(pos, 4)] = frame
            all_req = sorted(set(prev_report.requested_positions) | set(new_report.requested_positions))
            all_read = sorted(cached.keys())
            merged_report = SampleReport(
                duration=prev_report.duration,
                requested_positions=all_req,
                read_positions=all_read,
                frames_read=len(cached),
                read_success_rate=(len(cached) / len(all_req)) if all_req else 1.0,
                mode=self.mode,
            )
            self._reports[key] = merged_report

        ordered_pos = sorted(cached.keys())
        return [cached[p] for p in ordered_pos], self._reports[key]
