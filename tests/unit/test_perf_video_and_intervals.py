from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np

from surveillance.analysis.intervals import match_protection_windows, merged_intervals
from surveillance.video.video_io import TaskFrameCache, sample_frames_with_report


def _write_synthetic_video(path: Path, *, frames: int = 30, fps: float = 10.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (160, 120),
    )
    assert writer.isOpened()
    try:
        for i in range(frames):
            img = np.full((120, 160, 3), (i * 7) % 255, dtype=np.uint8)
            writer.write(img)
    finally:
        writer.release()
    return path


def test_task_frame_cache_coarse_to_fine_and_sequential_vs_seek(tmp_path: Path) -> None:
    video = _write_synthetic_video(tmp_path / "sample.mp4", frames=40, fps=10.0)

    # Sequential vs seek both produce valid SampleReport metadata
    seek_frames, seek_rep = sample_frames_with_report(str(video), count=4, max_width=80, mode="seek")
    seq_frames, seq_rep = sample_frames_with_report(str(video), count=4, max_width=80, mode="sequential")
    assert len(seek_frames) == 4
    assert len(seq_frames) == 4
    assert seek_rep.read_success_rate == 1.0
    assert seq_rep.read_success_rate == 1.0
    assert seek_rep.mode == "seek"
    assert seq_rep.mode == "sequential"

    # TaskFrameCache reuses coarse frames and only decodes missing positions on refine
    cache = TaskFrameCache(mode="seek")
    coarse_frames, rep1 = cache.get_frames(str(video), count=3, max_width=80)
    assert len(coarse_frames) == 3
    assert cache.decode_opens == 1

    # Requesting same or fewer frames hits cache with zero extra opens
    again_frames, _ = cache.get_frames(str(video), count=3, max_width=80)
    assert len(again_frames) == 3
    assert cache.decode_opens == 1

    # Refining to 6 frames decodes only missing positions
    refined_frames, rep2 = cache.get_frames(str(video), count=6, max_width=80)
    assert len(refined_frames) >= 6
    assert cache.decode_opens == 2
    assert rep2.frames_read >= 6


def _naive_match(
    clips: list[tuple[int, int]],
    windows: list[tuple[int, int]],
) -> list[bool]:
    return [any(w_start <= c_end and w_end >= c_start for w_start, w_end in windows) for c_start, c_end in clips]


def test_sweep_line_intervals_match_naive_reference_on_dense_nested_and_touching() -> None:
    rng = random.Random(42)
    # Touching, nested, and dense random intervals
    windows = [
        (10, 20),
        (20, 30),  # touching endpoint
        (12, 18),  # nested
        (50, 60),
    ]
    for _ in range(200):
        s = rng.randint(0, 1000)
        windows.append((s, s + rng.randint(0, 40)))

    clips = [(0, 10), (30, 35), (31, 35), (45, 50)]
    for _ in range(300):
        s = rng.randint(0, 1050)
        clips.append((s, s + rng.randint(1, 25)))

    starts, ends = merged_intervals(windows)
    assert all(starts[i] <= ends[i] for i in range(len(starts)))
    assert all(ends[i] < starts[i + 1] for i in range(len(starts) - 1))

    expected = _naive_match(clips, windows)
    actual = match_protection_windows(clips, windows)
    assert actual == expected
