"""Sweep-line interval merging and protection window matching (PERF-02)."""

from __future__ import annotations

import bisect
from typing import Iterable, Sequence, TypeVar

T = TypeVar("T")


def merged_intervals(intervals: Iterable[tuple[T, T]]) -> tuple[list[T], list[T]]:
    """Merge closed intervals in O(N log N); touching endpoints count as overlap."""
    merged: list[tuple[T, T]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return [start for start, _ in merged], [end for _, end in merged]


def interval_intersects_merged(
    start: T,
    end: T,
    merged_starts: Sequence[T],
    merged_ends: Sequence[T],
) -> bool:
    """Return True if closed interval [start, end] intersects any merged closed interval."""
    if not merged_starts:
        return False
    idx = bisect.bisect_right(merged_starts, end) - 1
    return idx >= 0 and merged_ends[idx] >= start


def interval_covered_by_merged(
    start: T,
    end: T,
    merged_starts: Sequence[T],
    merged_ends: Sequence[T],
) -> int:
    """Return index of merged interval covering [start, end], or -1 if uncovered."""
    if not merged_starts:
        return -1
    idx = bisect.bisect_right(merged_starts, start) - 1
    if idx >= 0 and merged_ends[idx] >= end:
        return idx
    return -1


def match_protection_windows(
    clip_intervals: Sequence[tuple[T, T]],
    protected_windows: Iterable[tuple[T, T]],
) -> list[bool]:
    """Sweep-line / binary-search match of clips against merged protection windows."""
    w_starts, w_ends = merged_intervals(protected_windows)
    return [
        interval_intersects_merged(start, end, w_starts, w_ends)
        for start, end in clip_intervals
    ]
