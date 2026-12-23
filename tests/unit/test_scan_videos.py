from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from surveillance.analysis.scan_videos import move_candidates_to_trash, remote_to_local, remote_to_trash


class ScanPathTest(unittest.TestCase):
    def test_remote_to_local_requires_remote_prefix(self):
        with self.assertRaises(ValueError):
            remote_to_local("/volume2/video.mp4", "/volume1", "/mnt")

    def test_remote_to_trash_preserves_relative_path(self):
        self.assertEqual(
            remote_to_trash(
                "/volume1/camera/2024/clip.mp4",
                "/volume1/camera",
                "/volume1/#recycle/camera",
            ),
            "/volume1/#recycle/camera/2024/clip.mp4",
        )

    def test_remote_to_trash_requires_source_root_prefix(self):
        with self.assertRaises(ValueError):
            remote_to_trash(
                "/volume1/other/clip.mp4",
                "/volume1/camera",
                "/volume1/#recycle/camera",
            )

    def test_both_legacy_move_routes_refuse_writes(self):
        with patch("surveillance.analysis.scan_videos.subprocess.run") as run:
            for via in ("local", "ssh"):
                with self.assertRaisesRegex(ValueError, "Preview only"):
                    move_candidates_to_trash(
                        "missing.csv", False, None, via, "/remote", "/local",
                        "/remote/camera", "/remote/trash", ssh_host="nas.example"
                    )
            run.assert_not_called()

    def test_dry_run_does_not_call_subprocess(self):
        src = "/volume1/camera/2024/clip.mp4"
        expected_dst = "/volume1/#recycle/camera/2024/clip.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "scan.csv"
            csv_path.write_text(f"remote_path,decision\n{src},empty_candidate\n", encoding="utf-8")

            with patch("surveillance.analysis.scan_videos.subprocess.run") as run:
                moved = move_candidates_to_trash(
                    str(csv_path),
                    dry_run=True,
                    max_count=None,
                    via="ssh",
                    remote_prefix="/volume1/camera",
                    local_prefix="/mnt/camera",
                    source_root="/volume1/camera",
                    trash_prefix="/volume1/#recycle/camera",
                )

        self.assertEqual(moved, [(src, expected_dst, "dry_run")])
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
