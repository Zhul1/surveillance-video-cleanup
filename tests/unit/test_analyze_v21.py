import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from surveillance.analysis import analyze_v21 as v21


AS_OF = dt.datetime(2026, 8, 4, 12, 0, tzinfo=v21.SHANGHAI)


def row(path: str, decision: str = "low_motion_candidate"):
    return {
        "scope": "living",
        "local_path": path,
        "decision": decision,
        "motion_avg": "0.0001",
        "motion_max": "0.0002",
        "duration": "60",
        "size_bytes": "1024",
        "error": "",
    }


def static_metrics(**updates):
    values = {
        "duration": 60.0,
        "frames_read": 8,
        "motion_avg": 0.0001,
        "motion_max": 0.0002,
        "ssim_avg": 0.998,
        "ssim_min": 0.996,
        "blur_median": 80.0,
        "brightness_mean": 100.0,
        "brightness_range": 2.0,
        "black_frame_fraction": 0.0,
        "white_frame_fraction": 0.0,
        "edge_density": 0.05,
        "entropy_mean": 5.0,
        "low_contrast_range": 60.0,
        "vertical_edge_ratio": 0.4,
        "person_frame_hits": 0,
        "face_frame_hits": 0,
        "person_max_height_ratio": 0.0,
        "child_probability": 0.0,
        "person_flags": [False] * 8,
    }
    values.update(updates)
    return values


class V21RulesTest(unittest.TestCase):
    def test_recent_30_days_is_protection_not_deletion_reason(self):
        recent_epoch = int((AS_OF - dt.timedelta(days=5)).timestamp())
        result = v21.base_result(row(f"/x/clip_{recent_epoch}.mp4"), AS_OF, static_metrics())
        self.assertTrue(result["recent_30d_protected"])
        self.assertTrue(result["permanent_protected"])
        self.assertEqual(result["star_rating"], 1)
        self.assertEqual(result["decision"], "permanent_protect")

    def test_child_detection_and_activity_are_permanently_protected(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        metrics = static_metrics(
            child_probability=0.72,
            person_frame_hits=2,
            face_frame_hits=1,
            motion_avg=0.01,
            motion_max=0.03,
            person_flags=[False, True, True, True],
        )
        result = v21.base_result(row(f"/x/clip_{old_epoch}.mp4"), AS_OF, metrics)
        self.assertTrue(result["child_detected"])
        self.assertTrue(result["child_activity"])
        self.assertTrue(result["permanent_protected"])
        self.assertEqual(result["star_rating"], 1)

    def test_alarm_keyword_is_permanently_protected(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        result = v21.base_result(row(f"/x/alarm_clip_{old_epoch}.mp4"), AS_OF, static_metrics())
        self.assertTrue(result["alarm_signal"])
        self.assertTrue(result["permanent_protected"])
        self.assertEqual(result["star_rating"], 1)

    def test_bedroom_privacy_occlusion_can_be_five_star_only_without_people(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        candidate_row = row(f"/x/clip_{old_epoch}.mp4")
        candidate_row["scope"] = "bedroom"
        metrics = static_metrics(
            blur_median=20,
            edge_density=0.015,
            low_contrast_range=20,
            vertical_edge_ratio=0.7,
        )
        result = v21.base_result(candidate_row, AS_OF, metrics)
        self.assertTrue(result["privacy_occlusion_likely"])
        self.assertEqual(result["star_rating"], 5)
        self.assertFalse(result["permanent_protected"])

        metrics["person_frame_hits"] = 1
        metrics["child_probability"] = 0.35
        protected = v21.base_result(candidate_row, AS_OF, metrics)
        self.assertEqual(protected["star_rating"], 1)
        self.assertTrue(protected["permanent_protected"])

    def test_event_buffer_protects_neighboring_clip(self):
        event_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        event = v21.base_result(
            row(f"/x/event_{event_epoch}.mp4"),
            AS_OF,
            static_metrics(child_probability=0.7, person_frame_hits=1),
        )
        neighbor = v21.base_result(
            row(f"/x/neighbor_{event_epoch + 120}.mp4"),
            AS_OF,
            static_metrics(),
        )
        self.assertEqual(neighbor["star_rating"], 5)
        v21.apply_event_buffers([event, neighbor], minutes=5)
        self.assertTrue(neighbor["event_buffer_protected"])
        self.assertEqual(neighbor["star_rating"], 1)

    def test_continuous_cluster_keeps_first_and_last_anchors(self):
        start = int((AS_OF - dt.timedelta(days=90)).timestamp())
        results = [
            v21.base_result(row(f"/x/clip_{start + offset}.mp4"), AS_OF, static_metrics())
            for offset in (0, 60, 120)
        ]
        self.assertEqual([item["star_rating"] for item in results], [5, 5, 5])
        v21.apply_time_clusters(results, max_gap_seconds=10)
        self.assertEqual([item["star_rating"] for item in results], [3, 5, 3])
        self.assertEqual(results[0]["decision"], "keep_cluster_anchor")
        self.assertEqual(results[2]["decision"], "keep_cluster_anchor")

    def test_output_directory_cannot_be_on_authorized_nas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "监控视频"
            with patch.object(v21, "AUTHORIZED_ROOTS", (root,)):
                with self.assertRaises(ValueError):
                    v21.validate_output_dir(root / "report")

    def test_scope_validation_rejects_escape_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            allowed = base / "allowed"
            room = allowed / "living"
            outside = base / "outside"
            room.mkdir(parents=True)
            outside.mkdir()
            clip = room / "clip.mp4"
            clip.write_bytes(b"x")
            escaped = outside / "escaped.mp4"
            escaped.write_bytes(b"x")
            link = room / "link.mp4"
            link.symlink_to(escaped)
            with patch.object(v21, "source_file", side_effect=lambda p: p), patch.object(v21, "AUTHORIZED_ROOTS", (allowed,)), patch.dict(
                v21.ROOM_ROOTS, {"living": room}, clear=True
            ):
                self.assertEqual(v21.validate_video_path("living", str(clip)), clip.resolve())
                with self.assertRaises(ValueError):
                    v21.validate_video_path("living", str(escaped))
                with self.assertRaises(ValueError):
                    v21.validate_video_path("living", str(link))

    def test_analysis_error_keeps_real_file_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            room = base / "living"
            room.mkdir()
            clip = room / "broken_1700000000.mp4"
            clip.write_bytes(b"not-video")
            broken = row(str(clip), decision="retain_unreadable")
            broken["size_bytes"] = "0"
            with patch.object(v21, "source_file", side_effect=lambda p: p), patch.object(v21, "AUTHORIZED_ROOTS", (base,)), patch.dict(
                v21.ROOM_ROOTS, {"living": room}, clear=True
            ), patch.object(v21, "analyze_content", side_effect=RuntimeError("broken")):
                result = v21.analyze_worker(broken, AS_OF.isoformat(), 8, 4)
            self.assertEqual(result["size_bytes"], len(b"not-video"))
            self.assertEqual(result["decision"], "keep_uncertain")

    def test_deep_person_hit_permanently_protects_candidate(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        result = v21.base_result(row(f"/x/clip_{old_epoch}.mp4"), AS_OF, static_metrics())
        self.assertEqual(result["star_rating"], 5)
        v21.apply_deep_person_result(
            result,
            {
                "deep_person_full_frame_hits": 1,
                "deep_person_crop_frame_hits": 0,
                "deep_person_max_confidence": 0.74,
                "deep_person_detected": True,
                "error": "",
            },
        )
        self.assertEqual(result["star_rating"], 1)
        self.assertTrue(result["permanent_protected"])
        self.assertTrue(result["child_detected"])
        self.assertIn("deep_person_detected_child_not_excluded", result["reasons"])

    def test_deep_person_error_keeps_candidate(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        result = v21.base_result(row(f"/x/clip_{old_epoch}.mp4"), AS_OF, static_metrics())
        v21.apply_deep_person_result(
            result,
            {
                "deep_person_full_frame_hits": 0,
                "deep_person_crop_frame_hits": 0,
                "deep_person_max_confidence": 0.0,
                "deep_person_detected": False,
                "error": "RuntimeError('model failed')",
            },
        )
        self.assertEqual(result["star_rating"], 3)
        self.assertEqual(result["decision"], "keep_uncertain")
        self.assertIn("deep_person_check_error", result["reasons"])

    def test_final_five_star_is_restricted_to_bedroom_privacy(self):
        old_epoch = int((AS_OF - dt.timedelta(days=90)).timestamp())
        living = v21.base_result(row(f"/x/living_{old_epoch}.mp4"), AS_OF, static_metrics())
        bedroom_row = row(f"/x/bedroom_{old_epoch}.mp4")
        bedroom_row["scope"] = "bedroom"
        privacy = v21.base_result(
            bedroom_row,
            AS_OF,
            static_metrics(
                blur_median=20,
                edge_density=0.015,
                low_contrast_range=20,
                vertical_edge_ratio=0.7,
            ),
        )
        self.assertEqual([living["star_rating"], privacy["star_rating"]], [5, 5])
        v21.restrict_five_star_to_privacy_occlusion([living, privacy])
        self.assertEqual(living["star_rating"], 4)
        self.assertEqual(living["decision"], "review_candidate")
        self.assertEqual(privacy["star_rating"], 5)


def test_error_exclusion_retains_closed_edges_and_independent_coverage():
    t = int((AS_OF - dt.timedelta(days=100)).timestamp())
    def clip(n):
        return v21.base_result(row(f"/x/clip_{t+n*60}.mp4"), AS_OF, static_metrics())
    def check(mode):
        clips = [clip(n) for n in range(40)]
        err = v21.base_result(row(f"/x/err_{t+20*60}.mp4"), AS_OF, None, "broken")
        if mode == "bound":
            err["_protected_until"] = clips[21]["_start"]
        if mode == "unknown":
            err["_start"] = None
        v21.apply_event_buffers([*clips, err], 5)
        assert not err["coverage_complete"]
        return clips
    clips = check("bound")
    assert clips[14]["event_buffer_protected"] and clips[26]["event_buffer_protected"]
    assert not clips[13]["event_buffer_protected"] and clips[27]["coverage_complete"]
    clips = check("unbounded")
    assert clips[13]["coverage_complete"] and not clips[14]["coverage_complete"]
    assert not clips[30]["coverage_complete"]
    assert not any(c["coverage_complete"] for c in check("unknown"))


def test_protected_duration_requires_consistent_packet_evidence(tmp_path):
    import json
    path = tmp_path / "synthetic.mp4"
    path.write_bytes(b"test")
    data = {"format":{"duration":"1"}, "streams":[{"duration":"1","start_time":"0","nb_frames":"1"}],
            "packets":[{"pts_time":"0","duration_time":"1"}]}
    with patch.object(v21.subprocess, "run") as run:
        run.return_value.stderr = b""
        run.return_value.stdout = json.dumps(data)
        assert v21.protected_duration(path) == 2
        data["streams"][0]["nb_frames"] = "2"
        run.return_value.stdout = json.dumps(data)
        assert v21.protected_duration(path) is None


def test_untrusted_packet_times_cannot_limit_protection(tmp_path):
    import json

    path = tmp_path / "bad.mp4"
    path.write_bytes(b"test")
    with patch.object(v21.subprocess, "run") as run:
        run.return_value.stderr = b""
        for start, pts, length in [("nan", 0, 1), (0, 1, 0), (0, 2, -1), (0, 0.5, 0.5)]:
            run.return_value.stdout = json.dumps({
                "format": {"duration": 1},
                "streams": [{"duration": 1, "start_time": start, "nb_frames": 1}],
                "packets": [{"pts_time": pts, "duration_time": length}],
            })
            assert v21.protected_duration(path) is None


def test_failed_model_cannot_supply_a_trusted_end(tmp_path):
    t = int((AS_OF - dt.timedelta(days=100)).timestamp())
    path = tmp_path / f"failed_{t}.mp4"
    path.write_bytes(b"test")
    with patch.object(v21, "validate_video_path", return_value=path):
        for duration in (None, 121):
            err = v21.base_result(row(str(path)), AS_OF, static_metrics(), "model failed")
            clips = [v21.base_result(row(f"/x/c_{t+i*60}.mp4"), AS_OF, static_metrics())
                     for i in range(20)]
            with patch.object(v21, "protected_duration", return_value=duration):
                v21.bound_errors([err])
            v21.apply_event_buffers([err, *clips])
            assert not err["coverage_complete"]
            if duration is None:
                assert clips[12]["coverage_issue"] == "unbounded_error"
            else:
                assert clips[7]["event_buffer_protected"]
                assert not clips[8]["event_buffer_protected"]
                assert clips[12]["coverage_complete"]


def test_ffprobe_exclusion_on_synthetic_video(tmp_path):
    import shutil
    import subprocess
    import pytest

    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg unavailable")
    path = tmp_path / "synthetic.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=s=160x90:d=2:r=10", "-c:v", "libx264", str(path)], check=True)
    assert v21.protected_duration(path) == 3


if __name__ == "__main__":
    unittest.main()
