"""Safety checks on synthetic bytes under temporary camera roots only."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from surveillance.safety import batch, paths


@pytest.fixture
def files(tmp_path, monkeypatch):
    work = tmp_path.resolve()
    root = work / "nas" / "videos" / "bedroom"
    other = root.with_name("living")
    dst = root / "archive"
    other.mkdir(parents=True)
    dst.mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOMS", (root, other))
    monkeypatch.setattr(paths, "mount_identity", lambda root: "host/share")
    monkeypatch.setattr(batch, "mount_identity", lambda root: "host/share")
    checks = []
    monkeypatch.setitem(sys.modules, "surveillance.safety.evidence",
                        SimpleNamespace(validate_evidence=lambda audit, videos: checks.append(videos),
                                        check_manual_keep=lambda audit, videos: None))
    a = root / "one.mp4"
    b = root / "two.mp4"
    a.write_bytes(b"synthetic one")
    b.write_bytes(b"synthetic two")
    audit = work / "v21-analysis.csv"
    audit.write_text("stub")
    (work / "run-manifest.json").write_text("{}")
    selection = work / "selected.json"
    out = work / "frozen"
    items = [{"src": str(a)}, {"src": str(b)}]

    def freeze(action="delete"):
        selection.write_text(json.dumps(items))
        return batch.freeze(action, selection, audit, out)

    return SimpleNamespace(a=a, b=b, other=other, items=items, audit=audit, out=out, dst=dst,
                           freeze=freeze, checks=checks, recovery=work / "recovery")


def events(files):
    return [json.loads(line) for line in (files.out / "receipt.jsonl").read_text().splitlines()]


def test_freeze_delete_restore_and_replay(files):
    f = files
    digest = f.freeze()
    assert f.a.exists() and f.b.exists()
    assert list(f.out.iterdir()) == [f.out / "manifest.json"]
    batch.execute(f.out, "delete", 2, digest)
    assert not f.a.exists() and not f.b.exists()
    assert [e["state"] for e in events(f)] == [
        "started", "isolated", "isolated", "pending", "done", "pending", "done", "complete"
    ]
    assert f.checks == [[f.a, f.b]] * 3
    recovery = batch.recover(f.out, digest, f.recovery)
    assert recovery != digest and not f.a.exists()
    batch.execute(f.recovery, "restore", 2, recovery)
    assert f.a.read_bytes() == b"synthetic one"
    assert f.b.read_bytes() == b"synthetic two"
    with pytest.raises(FileExistsError):
        batch.execute(f.out, "delete", 2, digest)
    assert f.a.exists()


@pytest.mark.parametrize("fault", ["empty", "duplicate", "extra", "outside", "symlink", "hardlink", "other"])
def test_freeze_rejects_unsafe_selection(files, fault):
    f = files
    if fault == "empty":
        f.items.clear()
    elif fault == "duplicate":
        f.items.append(f.items[0])
    elif fault == "extra":
        f.items[1]["dst"] = str(f.dst / "extra.mp4")
    elif fault == "outside":
        f.items[1]["src"] = str(f.audit)
    elif fault == "other":
        video = f.other / "two.mp4"
        video.write_bytes(b"video")
        f.items[1]["src"] = str(video)
    else:
        link = f.dst / "alias.mp4"
        if fault == "symlink":
            link.symlink_to(f.b)
        else:
            link.hardlink_to(f.b)
        f.items[1]["src"] = str(link)
    with pytest.raises(ValueError):
        f.freeze()
    assert f.a.exists() and f.b.exists() and not f.out.exists()


@pytest.mark.parametrize("fault", [
    "digest", "count", "action", "changed", "audit", "run_manifest", "tamper", "remount",
    "space", "copy", "corrupt", "copy_source_changed", "protected",
])
def test_execute_fails_closed(files, monkeypatch, fault):
    f = files
    digest = f.freeze()
    if fault == "digest":
        digest = "0" * 64
    if fault == "changed":
        f.b.write_bytes(b"synthetic NEW")
    if fault == "audit":
        f.audit.write_text("changed")
    if fault == "run_manifest":
        f.audit.with_name("run-manifest.json").write_text("changed")
    if fault == "tamper":
        (f.out / "manifest.json").write_text("{}")
    if fault == "remount":
        monkeypatch.setattr(batch, "mount_identity", lambda root: "other/share")
    if fault == "space":
        monkeypatch.setattr(batch.shutil, "disk_usage", lambda path: SimpleNamespace(free=0))
    if fault in {"copy", "corrupt", "copy_source_changed", "protected"}:
        copy = batch._copy

        def changed(src, dst, checksum):
            copy(src, dst, checksum)
            if src == f.b:
                if fault == "copy":
                    raise OSError("interrupted")
                if fault == "corrupt":
                    batch._backup(f.out, 0).write_bytes(b"bad")
                if fault == "copy_source_changed":
                    f.a.write_bytes(b"new")
                if fault == "protected":
                    f.audit.write_text("new protection")

        monkeypatch.setattr(batch, "_copy", changed)
    with pytest.raises((OSError, ValueError)):
        batch.execute(f.out, "move" if fault == "action" else "delete",
                      1 if fault == "count" else 2, digest)
    assert f.a.exists() and f.b.exists()


def test_partial_delete_keeps_unfinished_and_allows_partial_recovery(files, monkeypatch):
    f = files
    digest = f.freeze()
    unlink = batch.os.unlink

    def fail_second(path, *args, **kwargs):
        if path == f.b.name:
            raise OSError("interrupted")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as ctx:
        ctx.setattr(batch.os, "unlink", fail_second)
        with pytest.raises(OSError):
            batch.execute(f.out, "delete", 2, digest)
    assert not f.a.exists() and f.b.exists()
    assert [e["state"] for e in events(f)][-3:] == ["done", "pending", "stopped"]
    recovery = batch.recover(f.out, digest, f.recovery)
    batch.execute(f.recovery, "restore", 1, recovery)
    assert f.a.read_bytes() == b"synthetic one"


@pytest.mark.parametrize("fault", ["backup", "conflict"])
def test_recovery_does_not_overwrite(files, fault):
    f = files
    digest = f.freeze()
    batch.execute(f.out, "delete", 2, digest)
    recovery = batch.recover(f.out, digest, f.recovery)
    if fault == "backup":
        batch._backup(f.out, 1).write_bytes(b"changed")
    else:
        f.b.write_bytes(b"new clip")
    with pytest.raises(ValueError):
        batch.execute(f.recovery, "restore", 2, recovery)
    assert not f.a.exists()
    if fault == "conflict":
        assert f.b.read_bytes() == b"new clip"


@pytest.mark.parametrize("conflict", [True, False])
def test_move_and_reverse(files, conflict):
    f = files
    for item in f.items:
        item["dst"] = str(f.dst / Path(item["src"]).name)
    digest = f.freeze("move")
    if conflict:
        (f.dst / f.b.name).write_bytes(b"new")
        with pytest.raises(ValueError):
            batch.execute(f.out, "move", 2, digest)
        assert f.a.exists() and (f.dst / f.b.name).read_bytes() == b"new"
        return
    if sys.platform != "darwin":
        pytest.skip("renameatx_np is a macOS API")
    batch.execute(f.out, "move", 2, digest)
    assert not f.a.exists() and (f.dst / f.b.name).read_bytes() == b"synthetic two"
    recovery = batch.recover(f.out, digest, f.recovery)
    batch.execute(f.recovery, "restore", 2, recovery)
    assert f.a.read_bytes() == b"synthetic one"
    assert not list(f.dst.iterdir())


@pytest.mark.parametrize("change", ["source", "parent", "mount", "keep", "destination"])
def test_pending_flush_is_followed_by_last_check(files, monkeypatch, change):
    f = files
    action = "move" if change == "destination" else "delete"
    if action == "move":
        for item in f.items:
            item["dst"] = str(f.dst / Path(item["src"]).name)
    digest = f.freeze(action)
    record = batch._record

    def protect(audit, videos):
        raise ValueError("new manual keep")

    def change_after_flush(fp, **data):
        record(fp, **data)
        if data["state"] != "pending":
            return
        if change == "source":
            f.a.write_bytes(b"replaced")
        elif change == "parent":
            old_root = f.a.parent.with_name("old")
            f.a.parent.rename(old_root)
            f.a.parent.mkdir()
            f.a.write_bytes(b"new recording")
        elif change == "mount":
            monkeypatch.setattr(batch, "mount_identity", lambda root: "changed")
        elif change == "keep":
            monkeypatch.setattr(sys.modules["surveillance.safety.evidence"], "check_manual_keep", protect)
        else:
            (f.dst / f.a.name).write_bytes(b"new recording")

    monkeypatch.setattr(batch, "_record", change_after_flush)
    with pytest.raises(ValueError):
        batch.execute(f.out, action, 2, digest)
    assert f.a.exists()
    if change == "parent":
        assert (f.a.parent.with_name("old") / f.a.name).exists()
    if change == "destination":
        assert (f.dst / f.a.name).read_bytes() == b"new recording"
    assert events(f)[-1]["state"] == "stopped"
