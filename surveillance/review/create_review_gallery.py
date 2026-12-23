#!/usr/bin/env python3
"""Build read-only, multi-timepoint review galleries from a scan CSV."""

import argparse
import csv
from pathlib import Path
from surveillance.safety.paths import new_output_dir, video_input, write_jpeg, open_output

import cv2
import numpy as np

from surveillance.video.video_io import sample_frames


def read_frames(path: Path, count: int, width: int) -> list[np.ndarray]:
    frames, _ = sample_frames(str(path), count, max_width=width, clamp=None)
    if not frames:
        raise RuntimeError("no readable frames")
    return frames


def make_card(index: int, row: dict, frame_count: int, width: int) -> np.ndarray:
    try:
        frames = read_frames(video_input(Path(row["local_path"])), frame_count, width)
        if not frames:
            raise RuntimeError("no readable frames")
    except RuntimeError as exc:
        card = np.full((180, width * frame_count, 3), 235, dtype=np.uint8)
        cv2.putText(card, "UNREADABLE DURING REVIEW", (12, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (30, 30, 180), 2, cv2.LINE_AA)
        cv2.putText(card, "retain; do not classify as low value", (12, 112), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (30, 30, 30), 1, cv2.LINE_AA)
        header = np.full((42, card.shape[1], 3), 245, dtype=np.uint8)
        cv2.putText(header, f"#{index:03d}  {str(exc)[:48]}", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (25, 25, 25), 1, cv2.LINE_AA)
        return cv2.vconcat([header, card])
    height = max(frame.shape[0] for frame in frames)
    padded = [cv2.copyMakeBorder(frame, 0, height - frame.shape[0], 0, 0, cv2.BORDER_CONSTANT) for frame in frames]
    card = cv2.hconcat(padded)
    header = np.full((42, card.shape[1], 3), 245, dtype=np.uint8)
    label = f"#{index:03d}  p={row['person_hits']}  motion={float(row['motion_avg']):.6f}"
    cv2.putText(header, label, (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (25, 25, 25), 1, cv2.LINE_AA)
    return cv2.vconcat([header, card])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan-csv", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--min-motion", type=float, default=0.0, help="exclusive lower motion bound")
    parser.add_argument("--max-motion", type=float, default=0.0002)
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--frame-width", type=int, default=180)
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--rows-per-page", type=int, default=4)
    args = parser.parse_args()

    with args.scan_csv.open(encoding="utf-8", newline="") as handle:
        rows = [
            row
            for row in csv.DictReader(handle)
            if row["decision"] in {"keep", "empty_candidate"}
            and args.min_motion < float(row["motion_avg"]) <= args.max_motion
        ]
    rows.sort(key=lambda row: (float(row["motion_avg"]), row["local_path"]))
    args.out_dir = new_output_dir(args.out_dir)

    manifest = args.out_dir / "manifest.csv"
    with open_output(manifest) as handle:
        writer = csv.DictWriter(handle, fieldnames=["index", *rows[0].keys()])
        writer.writeheader()
        for index, row in enumerate(rows, start=1):
            writer.writerow({"index": index, **row})

    per_page = args.columns * args.rows_per_page
    for page_start in range(0, len(rows), per_page):
        cards = [make_card(index, row, args.frames, args.frame_width) for index, row in enumerate(rows[page_start : page_start + per_page], start=page_start + 1)]
        card_height = max(card.shape[0] for card in cards)
        card_width = max(card.shape[1] for card in cards)
        blank = np.full((card_height, card_width, 3), 255, dtype=np.uint8)
        cards = [cv2.copyMakeBorder(card, 0, card_height - card.shape[0], 0, card_width - card.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for card in cards]
        while len(cards) % args.columns:
            cards.append(blank.copy())
        page = cv2.vconcat([cv2.hconcat(cards[offset : offset + args.columns]) for offset in range(0, len(cards), args.columns)])
        page_number = page_start // per_page + 1
        out = args.out_dir / f"page-{page_number:02d}.jpg"
        write_jpeg(out, page, 88)
        print(out)
    print(f"candidates={len(rows)} manifest={manifest}")


if __name__ == "__main__":
    main()
