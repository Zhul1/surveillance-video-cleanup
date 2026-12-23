from __future__ import annotations

import csv
import datetime as dt
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from surveillance.analysis import analyze_v21
from surveillance.index.store import IndexStore
from surveillance.safety import paths as safety_paths


def _make_synthetic_clip(path: Path, *, frames: int = 30, fps: float = 10.0, value: int = 40) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (160, 128),
    )
    assert writer.isOpened()
    try:
        for _ in range(frames):
            writer.write(np.full((128, 160, 3), value, dtype=np.uint8))
    finally:
        writer.release()
    return path


def test_prefilter_cli_with_index_db_and_resume(tmp_path: Path) -> None:
    clip1 = _make_synthetic_clip(tmp_path / "bedroom" / "20260701120000_20260701120003.mp4")
    clip2 = _make_synthetic_clip(tmp_path / "bedroom" / "20260701120100_20260701120103.mp4")
    list_file = tmp_path / "list.tsv"
    list_file.write_text(f"bedroom\t{clip1}\nbedroom\t{clip2}\n", encoding="utf-8")

    out_csv = tmp_path / "prefilter.csv"
    db_path = tmp_path / "index.sqlite"

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "surveillance.analysis.prefilter_low_motion",
            "--list",
            str(list_file),
            "--out",
            str(out_csv),
            "--workers",
            "1",
            "--samples",
            "3",
            "--index-db",
            str(db_path),
            "--queue-factor",
            "2",
            "--resume",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "done " in proc.stdout
    with out_csv.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2

    with IndexStore(db_path) as store:
        assert store.export_summary()["total_videos"] == 2
        jobs = store._conn.execute("SELECT status, completed_items FROM jobs").fetchall()
        assert len(jobs) == 1
        assert jobs[0]["status"] == "completed"
        assert jobs[0]["completed_items"] == 2

    # Resuming again should not duplicate CSV rows or job items
    subprocess.run(
        [
            sys.executable,
            "-m",
            "surveillance.analysis.prefilter_low_motion",
            "--list",
            str(list_file),
            "--out",
            str(out_csv),
            "--workers",
            "1",
            "--samples",
            "3",
            "--index-db",
            str(db_path),
            "--resume",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    with out_csv.open(encoding="utf-8") as handle:
        rows_after = list(csv.DictReader(handle))
    assert len(rows_after) == 2


def test_analyze_v21_incremental_cache_and_replacement(tmp_path: Path, monkeypatch) -> None:
    bedroom_root = (tmp_path / "bedroom").resolve()
    clip = _make_synthetic_clip(bedroom_root / "20260701120000_20260701120003.mp4", frames=30, fps=10.0)
    monkeypatch.setattr(analyze_v21, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(analyze_v21, "source_file", lambda p: Path(p).resolve())
    monkeypatch.setattr(analyze_v21, "AUTHORIZED_ROOTS", (tmp_path.resolve(),))
    monkeypatch.setattr(analyze_v21, "ROOM_ROOTS", {"bedroom": bedroom_root, "living": (tmp_path / "living").resolve()})

    stage1_csv = tmp_path / "stage1.csv"
    with stage1_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["scope", "local_path", "decision", "motion_avg", "motion_max", "frames_read", "duration", "size_bytes", "elapsed", "error", "samples"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "scope": "bedroom",
                "local_path": str(clip),
                "decision": "low_motion_candidate",
                "motion_avg": "0.000000",
                "motion_max": "0.000000",
                "frames_read": "3",
                "duration": "3.000",
                "size_bytes": str(clip.stat().st_size),
                "elapsed": "0.01",
                "error": "",
                "samples": "3",
            }
        )

    db_path = tmp_path / "v21_index.sqlite"
    as_of = dt.datetime(2026, 8, 15, tzinfo=analyze_v21.SHANGHAI)
    args = SimpleNamespace(
        stage1_csv=stage1_csv,
        existing_analysis_csv=None,
        expected_count=1,
        context_csv=[],
        manual_keep=None,
        workers=1,
        low_motion_samples=8,
        activity_samples=4,
        person_model=None,
        deep_person_samples=4,
        deep_person_threshold=0.5,
        event_buffer_minutes=5,
        cluster_gap_seconds=120,
        index_db=db_path,
        rule_version="v2.1",
    )

    # First run: computes from source and populates cache
    res1, _ = analyze_v21.analyze_batches(args, as_of)
    assert len(res1) == 1
    assert not res1[0].get("_cache_hit")

    # Second run: exact cache hit without re-decoding
    res2, _ = analyze_v21.analyze_batches(args, as_of)
    assert len(res2) == 1
    assert res2[0].get("_cache_hit") is True

    # Rule-only change: reuses features without re-decoding
    args.rule_version = "v2.2"
    res3, _ = analyze_v21.analyze_batches(args, as_of)
    assert len(res3) == 1
    assert res3[0].get("_cache_hit") is True

    # Same-path replacement: must recompute
    _make_synthetic_clip(clip, frames=30, fps=10.0, value=120)
    with stage1_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["scope", "local_path", "decision", "motion_avg", "motion_max", "frames_read", "duration", "size_bytes", "elapsed", "error", "samples"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "scope": "bedroom",
                "local_path": str(clip),
                "decision": "low_motion_candidate",
                "motion_avg": "0.000000",
                "motion_max": "0.000000",
                "frames_read": "3",
                "duration": "3.000",
                "size_bytes": str(clip.stat().st_size),
                "elapsed": "0.01",
                "error": "",
                "samples": "3",
            }
        )
    res4, _ = analyze_v21.analyze_batches(args, as_of)
    assert len(res4) == 1
    assert not res4[0].get("_cache_hit")
