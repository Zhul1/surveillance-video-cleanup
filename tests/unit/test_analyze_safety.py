"""SAFE-01..03 on local fake camera roots, never production mounts."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest

from surveillance.analysis import analyze_v21 as v21

NOW = dt.datetime(2026, 8, 1, tzinfo=v21.SHANGHAI)
MIDNIGHT = int(dt.datetime(2026, 1, 1, tzinfo=v21.SHANGHAI).timestamp())


def source(name):
    return dict(local_path=str(name), scope="bedroom", size_bytes="1", decision="low_motion_candidate",
                duration="60", frames_read="3", samples="3", error="")


def metrics(**changes):
    values = dict(duration=60, frames_read=8, ssim_avg=0.999, blur_median=15, motion_avg=0.0001,
                  motion_max=0.0002, brightness_mean=90, brightness_range=1, edge_density=0.01,
                  low_contrast_range=15, vertical_edge_ratio=0.75, entropy_mean=4)
    return {**values, **changes}


def clip(offset=0, **changes):
    return v21.base_result(source(f"v_{MIDNIGHT + offset}.mp4"), NOW, metrics(**changes))


@pytest.mark.parametrize("filename", ["x.mp4", "2026-02-30_12-00-00.mp4", "20250430.mp4",
                                      "bad_0000000001.mp4", "future_1893456000.mp4"])
def test_invalid_clock_protected(filename):
    assert v21.base_result(source(filename), NOW, metrics())["permanent_protected"]


@pytest.mark.parametrize("change", [{"duration": 0}, {"duration": 181}, {"duration": float("nan")},
                                    {"frames_read": 7}, {"person_frame_hits": 1}, {"face_frame_hits": 1}])
def test_insufficient_clip_or_positive_signal_protected(change):
    assert clip(**change)["permanent_protected"]


def test_earliest_protected_end_is_inclusive():
    epoch = int((NOW - dt.timedelta(days=30, seconds=60)).timestamp())
    assert v21.base_result(source(f"v_{epoch}.mp4"), NOW, metrics())["recent_30d_protected"]
    assert not v21.base_result(source(f"v_{epoch-1}.mp4"), NOW, metrics())["recent_30d_protected"]


def test_only_one_crop_hit_is_enough():
    result = clip()
    v21.apply_deep_person_result(result, dict(deep_person_full_frame_hits=0,
        deep_person_crop_frame_hits=1, deep_person_max_confidence=0.51, deep_person_detected=False))
    assert result["permanent_protected"]


def test_window_touches_previous_day_event_and_never_crosses_cameras():
    event, candidate, other = clip(-360, person_frame_hits=1), clip(), clip()
    other["scope"] = "living"
    v21.apply_event_buffers([event, candidate, other])
    assert candidate["event_buffer_protected"]
    assert not other["event_buffer_protected"]


def test_fractional_second_gap_and_missing_model_block_eligibility():
    rows = [clip(i * 60) for i in range(-5, 6)]
    rows[0] = clip(-300, duration=59.999)
    v21.apply_event_buffers(rows)
    assert not rows[5]["coverage_complete"]
    assert rows[5]["coverage_issue"] == "timeline_gap"
    rows[0] = clip(-300)
    v21.apply_event_buffers(rows)
    v21.apply_time_clusters(rows)
    v21.finalize_evidence(rows)
    assert rows[5]["coverage_complete"]
    assert rows[5]["star_rating"] == 4
    assert not any(row["eligible"] for row in rows)


@pytest.mark.parametrize("step", ["content", "deep"])
def test_missing_frame_raises(monkeypatch, step):
    if step == "deep":
        monkeypatch.setattr("surveillance.video.video_io.sample_frames", lambda *a, **k: ([0]*3, 60))
        with pytest.raises(RuntimeError):
            v21.sample_original_frames("fake", 4)
    else:
        monkeypatch.setattr(v21, "sample_frames", lambda *a: ([0]*7, 60))
        with pytest.raises(RuntimeError):
            v21.analyze_content("fake", 8, full_person_detection=True)


def test_wrong_model_refused(tmp_path):
    model = tmp_path / "model"
    model.write_bytes(b"unverified")
    with pytest.raises(ValueError, match="SHA-256"):
        v21.refine_deep_people([clip()], model, 1, 4, 0.5)


@pytest.mark.parametrize("case", ["clear", "prior_event", "keep", "missing_frame", "old_audit", "gap", "no_model"])
def test_cli_with_cross_batch_neighbors(tmp_path, monkeypatch, case):
    root = tmp_path.resolve()
    room = root / "fake"
    room.mkdir()
    monkeypatch.setattr(v21, "AUTHORIZED_ROOTS", (room,))
    monkeypatch.setattr(v21, "ROOM_ROOTS", {"bedroom": room})
    monkeypatch.setattr(v21, "source_file", lambda p: p)
    monkeypatch.setattr(v21, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(v21, "analyze_content", lambda *a, **kw: metrics())
    monkeypatch.setattr(v21, "deep_person_worker", lambda *a: dict(deep_person_full_frame_hits=0,
                        deep_person_crop_frame_hits=0, deep_person_max_confidence=0, deep_person_detected=False))
    model = root / "model"
    model.write_bytes(b"placeholder")
    monkeypatch.setattr(v21, "MODEL_SHA256", v21.file_digest(model))
    neighbors = []
    for i in range(-6, 7):
        path = room / f"v_{MIDNIGHT + 60*i}.mp4"
        path.write_bytes(b"x")
        if i == 0:
            target = source(path)
            continue
        if i == -2 and case == "gap":
            continue
        res = v21.base_result(source(path), NOW, metrics(person_frame_hits=int(i == -6 and case == "prior_event")))
        if case == "old_audit":
            res.pop("stage1_frames_read")
        neighbors.append(res)
    if case == "missing_frame":
        target["frames_read"] = "2"
    context = root / "context.csv"
    v21.write_csv(context, neighbors)
    primary = root / "primary.csv"
    with primary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=target)
        writer.writeheader()
        writer.writerow(target)
    out = root / "report"
    argv = ["analyze", "--stage1-csv", str(primary), "--context-csv", str(context),
            "--expected-count", "1", "--out-dir", str(out), "--skip-gallery"]
    if case != "no_model":
        argv.extend(["--person-model", str(model)])
    if case == "keep":
        keep = root / "keep.list"
        keep.write_text(target["local_path"])
        argv.extend(["--manual-keep", str(keep)])
    monkeypatch.setattr(sys, "argv", argv)
    assert v21.main() == 0
    with (out / "v21-analysis.csv").open() as stream:
        audit, = csv.DictReader(stream)
    with (out / "five-star-candidates.csv").open() as stream:
        candidates = list(csv.DictReader(stream))
    manifest = json.loads((out / "run-manifest.json").read_text())
    assert manifest["audit_sha256"] == v21.file_digest(out / "v21-analysis.csv")
    assert manifest["candidates_sha256"] == v21.file_digest(out / "five-star-candidates.csv")
    assert (audit["eligible"] == "true") == (audit["star_rating"] == "5") == bool(candidates) == (case == "clear")
    if case == "clear":
        assert candidates == [audit]
        from surveillance.safety import evidence
        target_path = Path(target["local_path"])
        assert audit["source_sha256"] == v21.file_digest(target_path)
        assert manifest["context_digests"] == {str(context): v21.file_digest(context)}
        assert len(manifest["coverage_sources"][str(target_path)]) == 13
        assert manifest["coverage_sources"][str(target_path)][str(target_path)] == list(
            v21.file_identity(target_path.stat()))
        monkeypatch.setattr(evidence, "source_root", lambda p: room)
        monkeypatch.setattr(evidence, "source_file", lambda p: p)
        evidence.validate_evidence(out / "v21-analysis.csv", [target_path])
    if case == "prior_event":
        assert audit["event_buffer_protected"] == "true"
    if case == "keep":
        assert audit["manual_keep"] == "true"
        assert manifest["manual_keep_sha256"] == v21.file_digest(keep)
