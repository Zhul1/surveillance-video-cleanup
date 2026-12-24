from pathlib import Path

import pytest

from surveillance.safety import paths


def test_fresh_outputs_and_link_rejection(tmp_path):
    run = paths.new_output_dir(tmp_path / "run")
    assert run.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        paths.new_output_dir(run)
    link = tmp_path / "redirect"
    link.symlink_to(run)
    with pytest.raises(ValueError):
        paths.new_output_dir(link / "nested")
    with pytest.raises(ValueError):
        paths.output_file(link / "report")
    assert not list(run.iterdir())
    report = run / "report"
    report.write_text("original")
    with pytest.raises(FileExistsError):
        paths.output_file(report)
    alias = run / "hardlink"
    alias.hardlink_to(report)
    with pytest.raises(ValueError):
        paths.output_file(alias, resume=True)
    assert report.read_text() == "original"


def test_simulated_other_volume_and_missing_camera(tmp_path, monkeypatch):
    class OtherVolume:
        def stat(self):
            return type("Stat", (), {"st_dev": -1})
    monkeypatch.setattr(paths, "SYSTEM", OtherVolume())
    with pytest.raises(ValueError):
        paths.new_output_dir(tmp_path / "rejected")
    root = tmp_path / "share/监控视频/客厅"
    root.mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOMS", [root])
    with pytest.raises(ValueError, match="mount missing"):
        paths.source_root(root)


def test_simulated_smb_identity_and_metadata(tmp_path, monkeypatch):
    mount = tmp_path / "share"
    root = mount / "监控视频/卧室"
    root.mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOMS", [root])
    monkeypatch.setattr(Path, "is_mount", lambda self: self == mount)
    def table(share):
        monkeypatch.setattr(paths.subprocess, "check_output",
                            lambda *a, **kw: f"//user@host/{share} on {mount} (smbfs, nodev)")
    table("wrong")
    with pytest.raises(ValueError):
        paths.source_root(root)
    table("share")
    assert paths.mount_identity(root) == "host/share"
    video = root / "video.mp4"
    video.touch()
    assert paths.source_file(video) == video
    (root / "link").symlink_to(tmp_path)
    for name in ("#recycle", "@eaDir", "..", "link"):
        with pytest.raises(ValueError):
            paths.source_root(root / name / "video.mp4")


def test_output_rechecks_parent_at_write_and_refuses_overwrite(tmp_path):
    run = paths.new_output_dir(tmp_path / "run")
    target = paths.output_file(run / "report.csv")
    other = tmp_path / "other"
    run.rename(other)
    run.symlink_to(other)
    with pytest.raises(ValueError):
        paths.write_text(target, "blocked")
    assert not list(other.iterdir())
    output = other / "report.csv"
    paths.write_text(output, "original")
    with pytest.raises(FileExistsError):
        paths.write_text(output, "replacement")
    assert output.read_text() == "original"
    assert output.stat().st_mode & 0o077 == 0


def test_legacy_timestamp_execute_rejected_before_scan(monkeypatch, tmp_path):
    import sys
    from surveillance.inventory import classify_by_timestamp as classify

    monkeypatch.setattr(classify, "source_root", lambda *_: pytest.fail("unexpected camera access"))
    monkeypatch.setattr(sys, "argv", ["classify", "--execute", "--plan", str(tmp_path / "plan"),
                                     "--report", str(tmp_path / "report"), "--issues", str(tmp_path / "issues")])
    with pytest.raises(SystemExit, match="Preview only"):
        classify.main()
    assert not list(tmp_path.iterdir())


def test_new_output_dir_skips_mkdir_for_existing_parents(tmp_path, monkeypatch):
    real_mkdir = paths.os.mkdir
    attempted = []

    def guarded_mkdir(name, mode=0o700, dir_fd=None):
        attempted.append(name)
        if name != "run":
            raise PermissionError(1, "Operation not permitted", name)
        return real_mkdir(name, mode=mode, dir_fd=dir_fd)

    monkeypatch.setattr(paths.os, "mkdir", guarded_mkdir)
    run = paths.new_output_dir(tmp_path / "run")
    assert run.is_dir()
    assert attempted == ["run"]
