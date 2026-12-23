import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class SortIntoMonthsScriptTest(unittest.TestCase):
    def test_default_preview_blocks_explicit_move(self):
        repo_root = Path(__file__).resolve().parents[2]
        script = repo_root / "scripts" / "sort_into_months.sh"

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "source"
            year_dir = base / "2026"
            hour_dir = year_dir / "2026010203"
            video = hour_dir / "clip.mp4"
            hour_dir.mkdir(parents=True)
            video.write_bytes(b"x")

            env = {**os.environ, "SOURCE_BASE": str(base)}
            result = subprocess.run(
                [str(script)], check=True, env=env, text=True, capture_output=True
            )

            dst = year_dir / "202601" / "2026010203"
            self.assertIn("dry_run=1", result.stdout)
            rejected = subprocess.run([str(script)], env=dict(env, DRY_RUN="0"), capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertTrue(video.exists())
            self.assertFalse(dst.exists())

    def test_dry_run_reports_without_moving_or_creating_target(self):
        repo_root = Path(__file__).resolve().parents[2]
        script = repo_root / "scripts" / "sort_into_months.sh"

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "source"
            year_dir = base / "2026"
            hour_dir = year_dir / "2026010203"
            video = hour_dir / "clip.mp4"
            hour_dir.mkdir(parents=True)
            video.write_bytes(b"x")

            env = {**os.environ, "SOURCE_BASE": str(base), "DRY_RUN": "1"}
            result = subprocess.run(
                [str(script)], check=True, env=env, text=True, capture_output=True
            )

            dst = year_dir / "202601" / "2026010203"
            self.assertTrue((hour_dir / "clip.mp4").exists())
            self.assertFalse(dst.exists())
            self.assertFalse(dst.parent.exists())
            self.assertIn("dry_run=1", result.stdout)
            self.assertIn(f"dry_run\t{hour_dir}\t{dst}", result.stdout)


if __name__ == "__main__":
    unittest.main()
