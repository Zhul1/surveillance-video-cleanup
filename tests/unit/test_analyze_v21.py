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


if __name__ == "__main__":
    unittest.main()
