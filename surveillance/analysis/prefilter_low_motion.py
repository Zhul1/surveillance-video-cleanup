#!/usr/bin/env python3
"""Read-only three-frame motion prefilter for large surveillance batches."""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import threading
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from surveillance.index.store import IndexStore, VideoSnapshot
from surveillance.jobs.runner import BoundedJobRunner, JobItem
from surveillance.safety.paths import output_file, open_output, video_input


def parse_list(path: Path) -> list[tuple[str, str]]:
    entries = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            value = line.rstrip("\n")
            if not value:
                continue
            label, local_path = value.split("\t", 1)
            entries.append((label, local_path))
    return entries


def prefilter_one(label: str, local_path: str, samples: int, threshold: float) -> dict[str, object]:
    started = time.time()
    try:
        import cv2
        import numpy as np

        from surveillance.video.video_io import sample_frames

        local_path = str(video_input(Path(local_path)))
        frames_bgr, duration = sample_frames(local_path, samples, max_width=320, clamp=None, strict=True)
        frames = [
            cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
            for frame in frames_bgr
        ]
        if len(frames) < 2:
            raise RuntimeError("fewer than two readable frames")
        scores = [float(np.mean(cv2.absdiff(before, after) > 18)) for before, after in zip(frames, frames[1:])]
        average = float(np.mean(scores))
        maximum = float(np.max(scores))
        return {
            "scope": label,
            "samples": samples,
            "local_path": local_path,
            "decision": "low_motion_candidate" if average <= threshold else "activity_retained",
            "motion_avg": f"{average:.6f}",
            "motion_max": f"{maximum:.6f}",
            "frames_read": len(frames),
            "duration": f"{duration:.3f}",
            "size_bytes": os.path.getsize(local_path),
            "elapsed": f"{time.time() - started:.3f}",
            "error": "",
        }
    except Exception as exc:
        return {
            "scope": label,
            "samples": samples,
            "local_path": local_path,
            "decision": "retain_unreadable",
            "motion_avg": "",
            "motion_max": "",
            "frames_read": 0,
            "duration": "",
            "size_bytes": 0,
            "elapsed": f"{time.time() - started:.3f}",
            "error": repr(exc),
        }


FIELDS = ["scope", "local_path", "decision", "motion_avg", "motion_max", "frames_read", "duration", "size_bytes", "elapsed", "error", "samples"]


def append_rows(path: Path, rows: list[dict[str, object]]) -> None:
    exists = path.exists()
    with open_output(path, append=exists) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--motion-avg-candidate", type=float, default=0.005)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--index-db", type=Path, help="optional local SQLite index path for checkpoints")
    parser.add_argument("--queue-factor", type=int, default=3, help="bounded queue multiplier (2-4x workers)")
    parser.add_argument("--max-retries", type=int, default=1, help="per-item retries when using --index-db")
    args = parser.parse_args()
    if args.samples < 2 or args.workers < 1:
        parser.error("--samples must be at least 2 and --workers must be positive")

    args.out = output_file(args.out, resume=args.resume)
    entries = parse_list(args.list)
    if args.resume and args.out.exists():
        with args.out.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != FIELDS:
                parser.error("incompatible prefilter CSV; choose a fresh output path")
            completed = {row["local_path"] for row in reader}
        entries = [entry for entry in entries if entry[1] not in completed]
        print(f"resume_skipped={len(completed)}", flush=True)
    print(f"scan_count={len(entries)} workers={args.workers} samples={args.samples}", flush=True)

    totals: dict[str, int] = {"low_motion_candidate": 0, "activity_retained": 0, "retain_unreadable": 0}
    batch: list[dict[str, object]] = []
    started = time.time()

    if args.index_db:
        job_sig = hashlib.sha256(
            f"{args.out.resolve()}|{args.list.resolve()}|{args.samples}|{args.motion_avg_candidate}".encode("utf-8")
        ).hexdigest()[:24]
        with IndexStore(args.index_db) as store:
            runner = BoundedJobRunner(
                store,
                workers=args.workers,
                queue_factor=args.queue_factor,
                max_retries=args.max_retries,
                checkpoint_size=100,
            )
            existing_job = store._conn.execute(
                "SELECT job_id FROM jobs WHERE job_id = ?", (job_sig,)
            ).fetchone()
            if not (args.resume and existing_job is not None):
                job_id = job_sig if args.resume else f"{job_sig}-{int(time.time())}"
                runner.create_job(
                    "prefilter",
                    [
                        JobItem(key=local_path, payload={"label": label, "local_path": local_path})
                        for label, local_path in entries
                    ],
                    job_id=job_id,
                )
            else:
                job_id = job_sig

            write_lock = threading.Lock()
            processed = 0

            def _prefilter_job_worker(payload: dict[str, object], decode_sem: threading.Semaphore) -> dict[str, object]:
                nonlocal processed
                with decode_sem:
                    result = prefilter_one(
                        str(payload["label"]),
                        str(payload["local_path"]),
                        args.samples,
                        args.motion_avg_candidate,
                    )
                with write_lock:
                    decision = str(result["decision"])
                    totals[decision] = totals.get(decision, 0) + 1
                    batch.append(result)
                    processed += 1
                    if len(batch) >= 100:
                        append_rows(args.out, batch)
                        batch.clear()
                    if processed % 100 == 0 or processed == len(entries):
                        elapsed = max(1e-6, time.time() - started)
                        print(
                            f"progress={processed}/{len(entries)} rate={processed / elapsed:.2f}/s "
                            f"low_motion={totals.get('low_motion_candidate', 0)} "
                            f"retained={totals.get('activity_retained', 0)} unreadable={totals.get('retain_unreadable', 0)}",
                            flush=True,
                        )
                return result

            runner.run_job(job_id, _prefilter_job_worker)
            if batch:
                append_rows(args.out, batch)
                batch.clear()
            for row in entries:
                p = Path(row[1])
                if p.exists():
                    st = p.stat()
                    store.upsert_video(
                        VideoSnapshot(
                            scope=row[0],
                            camera=row[0],
                            local_path=str(p),
                            size_bytes=st.st_size,
                            mtime_ns=st.st_mtime_ns,
                            ctime_ns=st.st_ctime_ns,
                            dev=st.st_dev,
                            ino=st.st_ino,
                        )
                    )
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(prefilter_one, label, local_path, args.samples, args.motion_avg_candidate) for label, local_path in entries]
            for index, future in enumerate(as_completed(futures), start=1):
                result = future.result()
                decision = str(result["decision"])
                totals[decision] = totals.get(decision, 0) + 1
                batch.append(result)
                if len(batch) >= 100:
                    append_rows(args.out, batch)
                    batch.clear()
                if index % 100 == 0 or index == len(futures):
                    elapsed = time.time() - started
                    print(
                        f"progress={index}/{len(futures)} rate={index / elapsed:.2f}/s "
                        f"low_motion={totals.get('low_motion_candidate', 0)} "
                        f"retained={totals.get('activity_retained', 0)} unreadable={totals.get('retain_unreadable', 0)}",
                        flush=True,
                    )
        if batch:
            append_rows(args.out, batch)
    print("done " + " ".join(f"{name}={count}" for name, count in totals.items()), flush=True)


if __name__ == "__main__":
    main()
