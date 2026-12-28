import json
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from surveillance.chronocam import media, sources, storage, web
from surveillance.chronocam.__main__ import config, parser


@pytest.mark.parametrize(
    "name,expected",
    [
        ("客厅/2024010108/02M03S.mp4", "2024-01-01T08:02:03"),
        ("客厅/20240101/08/0203.MP4", "2024-01-01T08:02:03"),
        ("客厅/20240101/080203.mp4", "2024-01-01T08:02:03"),
        ("客厅/2024-01-01_08-02-03.mov", "2024-01-01T08:02:03"),
        ("客厅/clip_1704067200.mp4", "2024-01-01T08:00:00"),
        ("客厅/clip_1704067200123.mp4", "2024-01-01T08:00:00.123"),
        ("客厅/20240230_080000.mp4", ""),
        ("客厅/no_time.mp4", ""),
    ],
)
def test_camera_time(name, expected):
    root = Path("录像")
    camera, t = sources.metadata(root, root / name)
    assert camera == "客厅"
    assert sources.stamp(t).startswith(expected) if expected else t is None


def test_numeric_camera_ids_and_hour_folders():
    root = Path("录像")
    for camera in ("01", "02", "楼上/1", "楼上/2"):
        assert (
            sources.metadata(root, root / camera / "20240401/12/2233.mp4")[0] == camera
        )
    day = root / "20240401"
    assert (
        sources.metadata(day, day / "12/2233.mp4")[0]
        == sources.metadata(day, day / "13/2233.mp4")[0]
    )


@pytest.mark.parametrize("prefix", ["=", " +", "-", "@", "\t", "\n", "＝"])
def test_csv_unsafe_camera_names(prefix):
    name = prefix + "camera"
    assert sources.csv_text(name) == "'" + name
    assert sources.csv_text("01") == "01"


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_lock_database_rejects_linked_sidecars(tmp_path, suffix):
    other = tmp_path / "other"
    other.write_bytes(b"keep")
    (tmp_path / ("writer.sqlite" + suffix)).hardlink_to(other)
    with pytest.raises(ValueError), storage.exclusive(tmp_path):
        pytest.fail("linked sidecar accepted")
    assert other.read_bytes() == b"keep"


def test_boundaries(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    for name in ["#RECYCLE", "@eaDir", "normal"]:
        (root / name).mkdir()
        (root / name / "cam.MP4").write_bytes(b"fixture")
    outside = tmp_path / "out.mp4"
    outside.touch()
    (root / "link.mp4").symlink_to(outside)
    (root / "linked").symlink_to(tmp_path, target_is_directory=True)
    (record,) = sources.discover(root, sources.root_device(root))
    assert Path(record[0]).parent.name == "normal"
    with pytest.raises(ValueError):
        sources.verify(
            root, root.stat().st_dev, {"path": str(outside), "sig": record[1]}
        )
    with pytest.raises(ValueError):
        sources.root_device(root / "#RECYCLE")
    with pytest.raises(ValueError):
        sources.local(root / "linked" / "work")
    args = parser().parse_args(["scan", str(root), "--work", str(root / "out")])
    with pytest.raises(ValueError):
        config(args, root / "out")
    args.roi = [0, 0, float("nan"), 1]
    with pytest.raises(ValueError):
        config(args, tmp_path / "out")


def insert(db, i, camera, start, hits, known=True, first="", last=""):
    data = json.dumps({"known": known, "hits": hits, "first": first, "last": last})
    db.execute(
        """INSERT INTO clips(id,path,camera,start,result,duration,state)
                  VALUES(?,?,?,?,?,10,'done')""",
        (i, str(i), camera, start, data),
    )


def test_cross_midnight_no_gap_or_other_camera(tmp_path):
    t = 1704124790
    with closing(storage.connect(tmp_path, True)) as db:
        insert(db, 1, "a", t, [(9, 10)])
        insert(db, 2, "a", t + 10, [(0, 1)])
        insert(db, 3, "a", t + 20.001, [(0, 1)])
        insert(db, 4, "b", t + 20, [(0, 1)])
        insert(db, 5, "b", t + 30, [(1, 2)], known=False)
        insert(db, 6, "b", None, [(0, 1)])
        assert storage.plan(db, {"before": 2, "after": 12}) == 5
        assert storage.parts_for(db, 1) == [{"event": 1, "a": 7, "b": 10}]
        assert storage.parts_for(db, 2) == [{"event": 1, "a": 0, "b": 10}]
        assert storage.parts_for(db, 3)[0]["event"] != 1


def test_edge_change_and_neighbor_buffer(tmp_path):
    with closing(storage.connect(tmp_path, True)) as db:
        insert(db, 1, "a", 0, [], last="ff")
        insert(db, 2, "a", 10, [], first="00")
        insert(db, 3, "a", 20, [])
        insert(db, 4, "a", 30, [(1, 2)])
        assert (
            storage.plan(
                db, {"before": 2, "after": 2, "fps": 4, "area": 0.01, "delta": 18}
            )
            == 2
        )
        assert storage.parts_for(db, 1)[0]["a"] == 7.75
        assert storage.parts_for(db, 2)[0]["b"] == 2.25
        assert storage.parts_for(db, 3)[0]["a"] == 9
        assert storage.parts_for(db, 4)[0]["b"] == 4
        assert len(web.listing(db, {"filter": ["events"]})["items"]) == 4


def test_yolo_head_and_invalid_model():
    output = np.zeros((1, 84, 5), np.float32)
    output[0, [4, 19, 20], 0] = 0.8
    assert media.classify(output, 0.3) == ["人物", "猫", "狗"]
    assert media.classify(output.transpose(0, 2, 1), 0.9) == []
    output[0, 0, 1] = np.nan
    with pytest.raises(ValueError):
        media.classify(output, 0.5)
    with pytest.raises(ValueError):
        media.classify(np.zeros((1, 6, 10)), 0.5)


def test_byte_ranges():
    assert web.bounds("bytes=2-5", 10) == (2, 5)
    assert web.bounds("bytes=-3", 10) == (7, 9)
    assert web.bounds("bytes=2-", 10) == (2, 9)
    with pytest.raises(ValueError):
        web.bounds("bytes=11-12", 10)


def test_later_filter_and_media_swap(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    source = root / "video.mp4"
    source.write_bytes(b"old")
    replacement = tmp_path / "other.mp4"
    replacement.write_bytes(b"new")
    with closing(storage.connect(tmp_path, True)) as db:
        storage.put(db, "config", {"root": str(root), "device": root.stat().st_dev})
        insert(db, 1, "a", 0, [])
        insert(db, 2, "b", 0, [])
        db.execute(
            "UPDATE clips SET path=?,sig=?,size=3,review='later' WHERE id=1",
            (str(source), sources.signature(source.stat())),
        )
        assert [
            item["id"] for item in web.listing(db, {"filter": ["later"]})["items"]
        ] == [1]
        handler = object.__new__(web.Handler)
        handler.headers = {}
        # Simulate a replacement in the gap between validation and opening.
        original_open = Path.open
        monkeypatch.setattr(
            Path, "open", lambda path, mode: original_open(replacement, mode)
        )
        with pytest.raises(ValueError, match="源片已变化"):
            handler.media(db, 1)


def test_single_writer(tmp_path):
    with (
        storage.exclusive(tmp_path),
        pytest.raises(ValueError),
        storage.exclusive(tmp_path),
    ):
        pytest.fail("second writer")
