"""Check the public launch paths without starting a server or reading recordings."""

import csv
import importlib
from pathlib import Path
import subprocess
import sys

import pytest

from app import server


ROOT = Path(__file__).resolve().parents[2]
COMMANDS = (
    "analysis.analyze_v21",
    "analysis.prefilter_low_motion",
    "analysis.scan_videos",
    "inventory.build_pilot_sample",
    "inventory.classify_by_timestamp",
    "review.build_review_gallery",
    "review.create_review_gallery",
    "review.make_contact_sheets",
)


@pytest.mark.parametrize("module", COMMANDS)
def test_script_from_another_directory(module, tmp_path):
    if module in {"review.create_review_gallery", "review.make_contact_sheets"}:
        pytest.importorskip("cv2")
        pytest.importorskip("numpy")
    name = module.split(".")[-1]
    command = ROOT / "scripts" / f"{name}.py"
    # Isolated mode catches accidental dependencies on PYTHONPATH or the CWD.
    result = subprocess.run(
        [sys.executable, "-I", str(command), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "--help" in result.stdout
    assert not list(tmp_path.iterdir())
    assert callable(importlib.import_module(f"surveillance.{module}").main)


@pytest.mark.parametrize("module,attribute", [
    ("analysis.analyze_v21", "base_result"),
    ("analysis.scan_videos", "remote_to_local"),
    ("video.video_io", "sample_frames"),
])
def test_legacy_import_uses_package_implementation(module, attribute):
    legacy = importlib.import_module(f"scripts.{module.split('.')[-1]}")
    implementation = importlib.import_module(f"surveillance.{module}")
    assert getattr(legacy, attribute) is getattr(implementation, attribute)


def test_web_resources_resolve_outside_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for filename in ("index.html", "app.js", "styles.css"):
        assert (server.STATIC_DIR / filename).is_file()


def test_prefilter_worker_decodes_local_clip(tmp_path):
    """Exercise the CLI and its spawned worker with no external video."""
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    clip = tmp_path / "合成片段.avi"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 10, (96, 64))
    assert writer.isOpened()
    try:
        for _ in range(30):
            writer.write(np.full((64, 96, 3), 100, dtype=np.uint8))
    finally:
        writer.release()
    source = tmp_path / "sample.list"
    source.write_text(f"living\t{clip}\n", encoding="utf-8")
    output = tmp_path / "result.csv"
    subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/prefilter_low_motion.py"),
         "--list", str(source), "--out", str(output), "--workers", "1"],
        cwd=tmp_path, timeout=30, check=True,
    )
    with output.open(encoding="utf-8", newline="") as stream:
        row, = csv.DictReader(stream)
    assert row["error"] == ""
    assert row["frames_read"] == "3"
    assert row["decision"] == "low_motion_candidate"
    assert row["samples"] == "3"
    gallery = tmp_path / "contact"
    command = [sys.executable, "-I", str(ROOT / "scripts/make_contact_sheets.py"),
               "--path", str(clip), "--out-dir", str(gallery), "--frames", "4"]
    subprocess.run(command, cwd=tmp_path, timeout=30, check=True)
    image, = gallery.glob("*.jpg")
    assert cv2.imread(str(image)) is not None
    before = image.read_bytes()
    assert subprocess.run(command, cwd=tmp_path, timeout=30, capture_output=True).returncode != 0
    assert image.read_bytes() == before
