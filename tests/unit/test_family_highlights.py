import numpy as np

from surveillance.chronocam.highlights import rank, shortlist, signals


def test_different_depth_is_not_a_height_hint():
    f = {
        "poses": [],
        "faces": [],
        "people": [[0.2, 0.1, 0.2, 0.7, 0.9], [0.4, 0.4, 0.12, 0.4, 0.8]],
    }
    assert signals(f)["small"]
    f["people"][1][1] = 0.1
    assert not signals(f)["small"]


def test_child_hint_and_exception():
    pose = [[0.5, 0.2, 1], [0.5, 0.3, 1], [0.5, 0.45, 1]] + [[0, 0, 0]] * 6
    frame = {"poses": [pose], "faces": [[0.45, 0.15, 0.1, 0.11, 0.95]], "people": []}
    assert signals(frame)["proportion"] and not signals(frame)["multi"]
    row = {"id": 1, "room": "A", "start": 1700000000, "size": 9, "path": str(__file__)}
    assert rank(row, {3: frame}, 10, False)["interval"] == [0, 10]
    assert not rank(row, {3: frame}, 10, True)["interval"]
    assert not rank(row, {3: dict(frame, faces=[])}, 10, False)["interval"]


def test_review_budget_and_duplicates():
    rows = [
        {
            "id": i,
            "room": "A",
            "start": i * 60,
            "month": "01",
            "size": 10,
            "interval": [0, 10],
            "score": 10 - i,
            "failed": i == 0,
            "duplicate": None,
            "shortlist": False,
        }
        for i in range(10)
    ]
    items = shortlist(rows, {i: np.array([0.0]) for i in range(10)}, 20)
    assert [x["id"] for x in items if x["shortlist"]] == [1]
    assert rows[2]["duplicate"] == 1 and len(items) == 10


def test_missing_times_or_frames_are_protected():
    row = {"id": 1, "path": str(__file__), "size": 5, "start": None, "room": "客厅"}
    frame = {"people": [[0, 0, 0.2, 0.6, 0.9]] * 2, "poses": [], "faces": []}
    assert rank(row, {3: frame}, 10, False)["failed"]
    row["start"] = 1700000000
    for frames in ({}, {12: frame}):
        result = rank(row, frames, 10, False)
        assert result["failed"] and result["interval"] == []


def test_pilot_validates_cache_and_isolates_review_batches(tmp_path, monkeypatch):
    import json
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    import cv2
    import pytest
    from surveillance.chronocam import highlights, pose_cache

    audit = tmp_path / "audit"
    audit.mkdir()
    (tmp_path / "highlights").mkdir()
    (tmp_path / "highlights/pose").write_bytes(b"synthetic")
    (tmp_path / "0").mkdir()
    dbpath = tmp_path / "0/chronocam.sqlite"
    with closing(sqlite3.connect(dbpath)) as db:
        db.execute("CREATE TABLE clips(id,duration,state,path,sig,size,start)")
    sample = tmp_path / "sample.json"
    row = dict(
        id=1, path=str(tmp_path / "clip.mp4"), size=5, start=1700000000, room="客厅"
    )
    (audit / "1.json").write_text('{"selected":[3]}')
    image = audit / "1-3.jpg"
    assert cv2.imwrite(str(image), np.zeros((10, 10), dtype=np.uint8))
    calls = []

    def detect(*args, **kwargs):
        calls.append(1)
        return SimpleNamespace(stdout=b'{"poses":[],"faces":[],"people":[]}')

    monkeypatch.setattr(pose_cache.subprocess, "run", detect)
    pose_cache.extract(tmp_path)
    pose_cache.extract(tmp_path)
    assert len(calls) == 1
    pages = []
    for sig in ("a", "b"):
        row["sig"] = sig
        sample.write_text(json.dumps([row]))
        with closing(sqlite3.connect(dbpath)) as db:
            db.execute("DELETE FROM clips")
            db.execute(
                "INSERT INTO clips VALUES (1,10,'done',:path,:sig,:size,:start)", row
            )
            db.commit()
        assert len(highlights.build(tmp_path, 20)) == 1
        pages.append((tmp_path / "成长精选.html").read_text())
    assert pages[0] != pages[1] and "BATCH_ID" not in pages[0]
    assert cv2.imwrite(str(image), np.full((10, 10), 255, dtype=np.uint8))
    with pytest.raises(ValueError, match="姿态缓存"):
        highlights.build(tmp_path, 20)
    pose_cache.extract(tmp_path)
    assert len(calls) == 2
    with pytest.raises(ValueError, match="20"):
        highlights.build(tmp_path, 21)
    sample.write_text(json.dumps([dict(row, room="<b>")]))
    with pytest.raises(ValueError, match="房间"):
        highlights.build(tmp_path, 1)
