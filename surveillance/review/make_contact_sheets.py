#!/usr/bin/env python3
"""Create read-only multi-timepoint contact sheets for video review."""

import argparse
from pathlib import Path
from surveillance.safety.paths import new_output_dir, video_input, write_jpeg

import cv2
import numpy as np

from surveillance.video.video_io import sample_frames, sample_positions


def frames_at_times(path: Path, count: int) -> list:
    frames, duration = sample_frames(str(path), count, max_width=None, clamp=None)
    if not frames:
        raise RuntimeError("no readable frames")
    times = sample_positions(duration, count)
    resized = []
    for idx, frame in enumerate(frames, start=1):
        height, width = frame.shape[:2]
        target_width = 400
        frame = cv2.resize(frame, (target_width, round(height * target_width / width)))
        second = times[min(idx - 1, len(times) - 1)]
        cv2.putText(frame, f"{idx}/{count}  {second:.1f}s", (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 255), 2, cv2.LINE_AA)
        resized.append(frame)
    return resized


def make_sheet(frames: list, columns: int) -> object:
    if not frames:
        raise RuntimeError("no readable frames")
    height = max(frame.shape[0] for frame in frames)
    width = max(frame.shape[1] for frame in frames)
    blanks = [cv2.copyMakeBorder(frame, 0, height - frame.shape[0], 0, width - frame.shape[1], cv2.BORDER_CONSTANT) for frame in frames]
    while len(blanks) % columns:
        blanks.append(np.zeros((height, width, 3), dtype=np.uint8))
    rows = [cv2.hconcat(blanks[i : i + columns]) for i in range(0, len(blanks), columns)]
    return cv2.vconcat(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths-file", type=Path, help="one local video path per line")
    parser.add_argument("--path", type=Path, action="append", default=[], help="local video path; repeat as needed")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--columns", type=int, default=4)
    args = parser.parse_args()

    args.out_dir = new_output_dir(args.out_dir)
    paths = list(args.path)
    if args.paths_file:
        paths.extend(Path(line.strip()) for line in args.paths_file.read_text(encoding="utf-8").splitlines() if line.strip())
    if not paths:
        parser.error("provide --path or --paths-file")
    for index, path in enumerate(paths, start=1):
        token = f"{index:02d}_{path.stem}.jpg"
        sheet = make_sheet(frames_at_times(video_input(path), args.frames), args.columns)
        out = args.out_dir / token
        write_jpeg(out, sheet, 88)
        print(out)


if __name__ == "__main__":
    main()
