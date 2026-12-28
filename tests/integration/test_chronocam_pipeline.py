import csv
import json
import shutil
import subprocess
from contextlib import closing

import pytest

from surveillance.chronocam import media, pipeline, storage
from surveillance.chronocam.__main__ import config, main, parser

pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")),
    reason="FFmpeg required",
)


def generate(path, *, motion=False, sound=False, codec="libx264"):
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=black:s=320x180:r=10:d=6",
    ]
    if sound:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=600:duration=6", "-c:a", "aac"]
    if motion:
        cmd += [
            "-vf",
            "drawbox=x=5:y=5:w=70:h=70:color=white:t=fill:enable='between(t,2,3)'",
        ]
    if codec == "libx265":
        cmd += ["-x265-params", "pools=1:log-level=error"]
    if path.suffix == ".h265":
        cmd += ["-f", "hevc"]
    cmd += ["-c:v", codec, "-threads", "1", "-g", "10", "-n", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=20)


@pytest.fixture
def task(tmp_path):
    root = tmp_path / "原片"
    root.mkdir()
    work = tmp_path / "work"
    args = [
        "scan",
        str(root),
        "--work",
        str(work),
        "--before",
        "0.5",
        "--after",
        "0.5",
        "--dry-run",
    ]
    return root, work, args


def test_dry_run_export_resume_replace(task):
    root, work, args = task
    moving = root / "20230101_080000.mp4"
    quiet = root / "20230101_081000.mp4"
    generate(moving, motion=True, sound=True)
    generate(quiet)
    before = {p: p.read_bytes() for p in root.iterdir()}
    assert main(args) == 0
    assert not (work / "exports").exists()
    report = json.loads((work / "report.json").read_text())
    s = report["status"]
    assert s["events"] == 1 and 1 < s["useful_s"] < 5
    assert s["metrics"]["speed"] > 0 and s["metrics"]["workers"] == 2
    assert report["source_action"] == "none"
    assert pipeline.export(work) == 1
    (out,) = list(work.rglob("*.mp4"))
    video, audio, _ = media.probe(out)
    assert video["codec_name"] == "h264" and audio == ["aac"]
    assert s["useful_s"] <= float(video["duration"]) < 6
    assert {p: p.read_bytes() for p in root.iterdir()} == before
    assert main(["resume", "--work", str(work)]) == 0
    with closing(storage.connect(work)) as db:
        assert storage.get(db, "status")["cached"] == 2
        db.execute("UPDATE clips SET review='keep' WHERE path=?", (str(quiet),))
        db.commit()
    assert pipeline.export(work) == 2
    quiet.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="变化"):
        pipeline.export(work)
    assert main([*args, "--retries", "1"]) == 2
    with closing(storage.connect(work)) as db:
        row = db.execute("SELECT * FROM clips WHERE path=?", (str(quiet),)).fetchone()
        assert row["review"] == "" and row["state"] == "failed" and row["attempts"] == 2
        assert storage.get(db, "status")["cached"] == 1
        assert not storage.parts_for(db, row["id"])


def test_alarm_in_selected_root_and_csv_camera_on_resume(task):
    root, work, args = task
    root = root.rename(root.parent / "=alarm")
    args[1] = str(root)
    generate(root / "20230101_080000.mp4")
    assert main(args) == 0
    with closing(storage.connect(work)) as db:
        assert storage.get(db, "status")["useful_s"] == 6
        # Older inventories omitted the selected root's keywords.
        db.execute("UPDATE clips SET alarm=0,camera='old'")
        db.commit()
    assert main(["resume", "--work", str(work)]) == 0
    with closing(storage.connect(work)) as db:
        assert storage.get(db, "status")["cached"] == 1
        assert db.execute("SELECT camera FROM clips").fetchone()[0] == "=alarm"
    assert pipeline.export(work) == 1
    for path in (work / "manifest.csv", next(work.rglob("outputs.csv"))):
        with path.open(encoding="utf-8", newline="") as f:
            assert next(csv.DictReader(f))["摄像头"] == "'=alarm"


def test_moved_workspace_cannot_write_to_source(task):
    root, work, args = task
    assert main(args) == 0
    nested = work.rename(root / "nested")
    before = {p: p.read_bytes() for p in nested.iterdir()}
    modified = nested.stat().st_mtime_ns
    with pytest.raises(ValueError, match="分开"):
        pipeline.export(nested)
    with pytest.raises(SystemExit):
        main(["resume", "--work", str(nested)])
    assert {p: p.read_bytes() for p in nested.iterdir()} == before
    assert nested.stat().st_mtime_ns == modified


def test_audio_static_person_and_roi(task, monkeypatch):
    root, work, args = task
    clip = root / "quiet.mp4"
    generate(clip, sound=True)
    cfg = config(parser().parse_args(args), work)
    assert not media.analyze(clip, cfg)["hits"]
    assert media.analyze(clip, {**cfg, "audio_db": -38})["labels"] == ["声音"]
    monkeypatch.setattr(media, "detect", lambda frame, cfg: ["人物"])
    person = media.analyze(clip, {**cfg, "yolo": "mock"})
    assert person["labels"] == ["人物"] and person["hits"] == [(0, 6)]
    motion = root / "motion.mp4"
    generate(motion, motion=True)
    assert not media.analyze(motion, {**cfg, "roi": [0.5, 0.5, 1, 1]})["hits"]


@pytest.mark.parametrize(
    "ext,codec", [(".h264", "libx264"), (".h265", "libx265"), (".mp4", "libx265")]
)
def test_codecs(task, ext, codec):
    root, work, args = task
    if codec not in subprocess.check_output(
        ["ffmpeg", "-hide_banner", "-encoders"], text=True
    ):
        pytest.skip("missing encoder")
    clip = root / ("sample" + ext)
    generate(clip, motion=True, codec=codec)
    cfg = config(parser().parse_args(args), work)
    result = media.analyze(clip, cfg)
    assert "运动" in result["labels"]
    out = work.with_suffix(ext)
    media.copy_clip(clip, out, 1, 4, result["duration"])
    if ext != ".mp4":
        assert clip.read_bytes() == out.read_bytes()
    else:
        assert media.probe(out)[0]["codec_name"] == "hevc"


def test_pause_before_dispatch_and_resume(task, monkeypatch):
    root, work, args = task
    generate(root / "quiet.mp4")
    original = pipeline.inventory

    def pause(db, *args):
        out = original(db, *args)
        storage.put(db, "pause", True)
        db.commit()
        return out

    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "inventory", pause)
        assert main(args) == 0
    with closing(storage.connect(work)) as db:
        assert storage.get(db, "status")["phase"] == "已暂停"
        assert db.execute("SELECT attempts FROM clips").fetchone()[0] == 0
    assert main(["resume", "--work", str(work)]) == 0
    with closing(storage.connect(work)) as db:
        assert storage.get(db, "status")["done"] == 1
