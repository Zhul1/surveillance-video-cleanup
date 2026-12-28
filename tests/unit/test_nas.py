import os
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from surveillance.chronocam import nas

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX worker")


def folders(tmp_path):
    root = tmp_path / "input"
    state = tmp_path / "state"
    root.mkdir()
    state.mkdir()
    return root, state


def test_resume_change_protect_and_exclude(tmp_path, monkeypatch):
    root, state = folders(tmp_path)
    (root / "#recycle").mkdir()
    (root / "#recycle" / "a.mp4").touch()
    p = root / "=bad<script>.mp4"
    p.touch()
    (root / "link.mp4").symlink_to(p)
    calls = []

    def analyze(path, net):
        calls.append(1)
        if path.stat().st_size:
            raise ValueError()
        return 60, 1, 5, "[]", bytes(144), b"x"

    monkeypatch.setattr(nas, "analyze", analyze)
    with closing(sqlite3.connect(state / "a.db")) as db:
        args = (db, root, state, None, 0, 1, lambda: False)
        nas.run(*args)
        nas.run(*args)
        assert calls == [1]
        page = (state / "index.html").read_text()
        assert page.count("<script>") == 1 and "bad&lt;script&gt;" in page
        assert "script-src 'sha256-" in page and "bad<script>" not in page
        assert "'=bad" in (state / "review.csv").read_text()
        p.write_bytes(b"bad")
        nas.run(*args)
        assert len(calls) == 3 and "异常保护" in (state / "review.csv").read_text()
        assert p.read_bytes() == b"bad"
        other = tmp_path / "other"
        other.mkdir()
        with pytest.raises(ValueError):
            nas.database(db, other)


def test_pause_limit_and_disk_guard(tmp_path, monkeypatch):
    root, state = folders(tmp_path)
    for n in range(3):
        (root / f"{n}.mp4").touch()
    monkeypatch.setattr(nas, "analyze", lambda *_: (1, 0, 0, "[]", bytes(144), b"x"))
    with closing(sqlite3.connect(state / "a.db")) as db:
        assert nas.run(db, root, state, None, 0, 10**20, lambda: False) == 3
        nas.run(db, root, state, None, 0, 1, lambda: True)
        assert db.execute("select count(*) from clips").fetchone()[0] == 0
        nas.run(db, root, state, None, 1, 1, lambda: False, False)
        assert db.execute("select count(*) from clips").fetchone()[0] == 1
        assert "data:image" not in (state / "index.html").read_text()


def test_groups_stop_at_gaps():
    rows = [
        {"start": t, "duration": 1, "level": 0, "grid": bytes(144)}
        for t in [1, 2, 3.1, None, 4]
    ]
    assert [(g, s) for _, g, s in nas.grouped(rows)] == [
        (1, False),
        (1, True),
        (2, False),
        (3, False),
        (4, False),
    ]


def test_single_and_different_heights():
    one = {"faces": [], "poses": [], "people": [[0.1, 0.1, 0.3, 0.7, 0.8]]}
    assert nas.priority(one) == 1
    one["people"].append([0.43, 0.45, 0.2, 0.35, 0.9])
    assert nas.priority(one) == 4


def test_decode_extra_frames(tmp_path):
    pytest.importorskip("av")
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    path = tmp_path / "test.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=320x180:d=6:r=10",
            "-c:v",
            "libx264",
            "-g",
            "10",
            str(path),
        ],
        check=True,
    )

    class Single:
        def infer(self, _):
            return [[0] * 4 + [120, 180, 120, 100, 0, 0, 0, 0, 0.8]]

    duration, level, _, frames, *_ = nas.analyze(path, Single())
    assert duration == 6 and level == 1 and len(nas.json.loads(frames)) == 5


def test_review_priority_keeps_weak_and_unseen():
    weak = [0, 1, 1, [0.44]]
    medium = [1, 1, 1, [0.51]]
    assert nas.review_tier(1, [weak, medium]) == "弱线索复核"
    assert nas.review_tier(1, [medium, [2, 1, 1, [0.5]]]) == "优先复核"
    assert nas.review_tier(4, [weak]) == "优先复核"
    assert nas.review_tier(0, []) == "未检出抽查"
    assert nas.review_tier(5, []) == "异常保护"


def test_review_marks_are_proposals_only():
    from surveillance.chronocam.review_panel import card, panel

    page = panel("复核", "", [card(1, "抽查", "1.jpg", "样本")])
    assert "<option>不需要保留（待删除确认）</option>" in page
    assert "原片保持不变" in page
    assert "低价值待核" not in page


@pytest.mark.parametrize(
    "name",
    [
        "analysis.sqlite",
        "analysis.sqlite-journal",
        "lock",
        "review.tmp",
        "progress.json",
        "index.html",
    ],
)
@pytest.mark.parametrize("hardlink", [True, False])
def test_state_links_rejected_before_writing(tmp_path, name, hardlink):
    root, state = folders(tmp_path)
    source = root / "untouched.mp4"
    source.write_bytes(b"original")
    target = state / name
    if hardlink:
        target.hardlink_to(source)
    else:
        target.symlink_to(source)
    with (
        closing(sqlite3.connect(":memory:")) as db,
        pytest.raises(ValueError, match="unsafe state file"),
    ):
        nas.run(db, root, state, None, 0, 1, lambda: False)
    assert source.read_bytes() == b"original"
    assert list(state.iterdir()) == [target]


def test_consecutive_failures_and_persistent_pause(tmp_path, monkeypatch):
    root, state = folders(tmp_path)
    good = root / "3.mp4"
    good.touch()
    attempts = []

    def analyze(path, _net):
        attempts.append(path.name)
        if path != good:
            raise ValueError("synthetic bad file")
        return 1, 1, 0, "[]", bytes(144), b"x"

    monkeypatch.setattr(nas, "analyze", analyze)
    monkeypatch.setattr(nas.time, "sleep", lambda _: None)
    with closing(sqlite3.connect(":memory:")) as db:
        args = db, root, state, None, 0, 1, lambda: False
        assert nas.run(*args) == 0
        for n in (0, 1, 2, 4, 5, 6):
            (root / f"{n}.mp4").touch()
        assert nas.run(*args) == 0
        assert not (state / "PAUSE").exists()
        assert attempts.count("3.mp4") == 1 and attempts.count("6.mp4") == 2
        for n in (7, 8, 9):
            (root / f"{n}.mp4").touch()
        assert nas.run(*args) == 2
        assert (state / "PAUSE").is_file()
        assert "连续异常" in (state / "progress.json").read_text()


def test_startup_disk_reserve_returns_three(tmp_path, monkeypatch):
    pytest.importorskip("av")
    root, state = folders(tmp_path)
    monkeypatch.setattr(nas, "SOURCE", root)
    monkeypatch.setattr(nas, "STATE", state)
    monkeypatch.setattr(nas, "bound", lambda _: True)
    monkeypatch.setattr(nas, "detector", lambda: None)
    monkeypatch.setattr(nas.signal, "signal", lambda *_: None)
    monkeypatch.setattr(nas.os, "umask", lambda _: None)
    monkeypatch.setattr(
        nas.os, "statvfs", lambda _: type("FS", (), {"f_flag": nas.os.ST_RDONLY})
    )
    monkeypatch.setattr(
        nas.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 0})
    )
    monkeypatch.setattr(sys, "argv", ["nas", "run"])
    assert nas.main() == 3
    assert not (state / "analysis.sqlite").exists()


def test_zero_is_not_an_explicit_limit(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["nas", "run", "--limit", "0"])
    with pytest.raises(SystemExit):
        nas.main()


def test_replaced_previews_do_not_lose_their_slot(tmp_path, monkeypatch):
    root, state = folders(tmp_path)
    for n in range(12):
        (root / f"{n}.mp4").touch()
    monkeypatch.setattr(nas, "analyze", lambda *_: (1, 1, 0, "[]", bytes(144), b"x"))
    with closing(sqlite3.connect(":memory:")) as db:
        args = db, root, state, None, 0, 1, lambda: False
        assert nas.run(*args) == 0
        (root / "4.mp4").write_bytes(b"replacement")
        assert nas.run(*args) == 0
        assert (state / "index.html").read_text().count("<article ") == 12


def test_review_cards_refuse_external_resources():
    from surveillance.chronocam.review_panel import card

    with pytest.raises(ValueError):
        card(1, "抽查", "https://example.org/image.jpg", "")
    with pytest.raises(ValueError):
        card(1, "抽查", "1.jpg", "", "//example.org/video.mp4")
    assert "打开原片" in card(1, "抽查", "1.jpg", "", "file:///example.mp4")


def test_shell_controls_reject_unsafe_paths(tmp_path):
    if os.getuid() == 0:
        pytest.skip("NAS launcher requires a non-root account")
    root, state = folders(tmp_path.resolve())
    (state / ".chronocam").touch()
    launcher = Path(__file__).resolve().parents[2] / "nas" / "chronocam.sh"

    def invoke(action, source):
        return subprocess.run(
            ["sh", launcher, action, source, state], capture_output=True, check=False
        )

    for name in ("#RECYCLE", "@eadir", "$RECYCLE.BIN", ".Trashes"):
        excluded = root / name
        excluded.mkdir()
        assert invoke("pause", excluded).returncode == 1
    assert not (state / "PAUSE").exists()
    secret = root / "source.mp4"
    secret.write_bytes(b"private")
    (state / "progress.json").hardlink_to(secret)
    status = invoke("status", root)
    assert status.returncode == 1 and not status.stdout
    (state / "progress.json").unlink()
    assert invoke("pause", root).returncode == 0
    assert (state / "PAUSE").is_file()
    (state / "PAUSE").unlink()
    (state / "PAUSE").symlink_to(secret)
    assert invoke("pause", root).returncode == 1
    assert secret.read_bytes() == b"private"


def test_offline_worker_imports_from_packaged_sources(tmp_path):
    """Reproduce the restricted module list without invoking Docker or reading weights."""
    repo = Path(__file__).resolve().parents[2]
    build = (repo / "nas/build.sh").read_text()
    modules = re.search(r"for name in (.+); do", build)[1].split()
    files = [f"surveillance/chronocam/{module}.py" for module in modules]
    files.extend(re.findall(r"surveillance/safety/\w+\.py", build))
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / file, tmp_path / file)
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys; sys.path.insert(0, '.'); import surveillance.chronocam.nas",
        ],
        cwd=tmp_path,
        check=True,
    )
