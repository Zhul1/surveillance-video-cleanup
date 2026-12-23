"""Synthetic end-to-end bridge from analysis CSV to frozen, recoverable batch."""
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from surveillance.analysis import analyze_v21 as rating
from surveillance.safety import batch, evidence, paths, policy


def test_shared_protections():
    assert rating.PROTECTED_KEYWORDS == policy.PROTECTED_KEYWORDS
    assert {"保留", "event", "favorite", "panic", "alert", "警报", "human"} <= set(policy.PROTECTED_KEYWORDS)


@pytest.mark.parametrize("mode", ["clear", "protected", "changed", "neighbor", "pair", "neighbor_after_freeze"])
def test_review_to_restore(tmp_path, monkeypatch, mode):
    # Real rating rules, CSV serialization, evidence validation and file operations.
    # Substitute only the physical SMB mount, image processing and ONNX model.
    work = tmp_path.resolve()
    room = work / "share" / "videos" / "bedroom"
    room.mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOMS", (room,))
    monkeypatch.setattr(paths, "mount_identity", lambda root: "mock/share")
    monkeypatch.setattr(batch, "mount_identity", lambda root: "mock/share")
    monkeypatch.setattr(rating, "AUTHORIZED_ROOTS", (room.parent,))
    monkeypatch.setattr(rating, "ROOM_ROOTS", {"bedroom": room})
    monkeypatch.setattr(rating, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(rating, "analyze_content", lambda *a, **kw: dict(
        duration=60, frames_read=8, ssim_avg=0.999, blur_median=15, motion_avg=0.0001,
        motion_max=0.0002, brightness_mean=90, brightness_range=1, edge_density=0.01,
        low_contrast_range=15, vertical_edge_ratio=0.75, entropy_mean=4,
    ))
    monkeypatch.setattr(rating, "deep_person_worker", lambda *a: dict(
        deep_person_full_frame_hits=0, deep_person_crop_frame_hits=0,
        deep_person_max_confidence=0, deep_person_detected=False,
    ))
    model = work / "test-model"
    model.write_bytes(b"synthetic model")
    monkeypatch.setattr(rating, "MODEL_SHA256", rating.file_digest(model))

    videos, rows = [], []
    for i in range(13):
        camera = "保留" if mode == "protected" and i == 6 else "cam"
        video = room / f"{camera}_{1704067200 + i * 60}.mp4"
        video.write_bytes(f"synthetic video {i}".encode())
        videos.append(video)
        rows.append(dict(scope="bedroom", local_path=str(video), duration=60, samples=3,
                         frames_read=3, decision="low_motion_candidate",
                         size_bytes=video.stat().st_size, error=""))
    stage1 = work / "stage1.csv"
    with stage1.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = work / "review"
    monkeypatch.setattr(sys, "argv", [
        "analyze", "--stage1-csv", str(stage1), "--expected-count", str(len(videos)),
        "--person-model", str(model), "--out-dir", str(report), "--skip-gallery",
    ])
    assert rating.main() == 0
    audit = report / "v21-analysis.csv"
    target = videos[6]
    selection = work / "selection.json"
    chosen = [target, videos[7]] if mode == "pair" else [target]
    selection.write_text(json.dumps([{"src": str(path)} for path in chosen]))
    frozen = work / "frozen"
    originals = {path: path.read_bytes() for path in videos}
    if mode == "changed":
        target.write_bytes(b"x" * len(originals[target]))
    if mode == "neighbor":
        videos[4].write_bytes(b"changed")
    if mode in {"protected", "changed", "neighbor"}:
        with pytest.raises(ValueError):
            batch.freeze("delete", selection, audit, frozen)
        assert not frozen.exists()
        assert all(p.exists() for p in videos)
        return

    evidence.validate_evidence(audit, [target])
    digest = batch.freeze("delete", selection, audit, frozen)
    assert target.exists()
    if mode == "neighbor_after_freeze":
        videos[4].write_bytes(b"changed")
        with pytest.raises(ValueError):
            batch.execute(frozen, "delete", 1, digest)
        assert target.exists()
        return
    batch.execute(frozen, "delete", len(chosen), digest)
    assert not target.exists()
    assert set(room.iterdir()) == set(videos) - set(chosen)
    recovery = work / "recovery"
    restore_digest = batch.recover(frozen, digest, recovery)
    batch.execute(recovery, "restore", len(chosen), restore_digest)
    assert {p: p.read_bytes() for p in room.iterdir()} == originals
