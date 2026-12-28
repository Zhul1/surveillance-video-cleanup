import pytest

from surveillance.chronocam.adaptive import combine, needs_second_look

EMPTY = {"faces": [], "people": [], "poses": []}
ONE = {**EMPTY, "people": [[0.2, 0.1, 0.2, 0.6, 0.9]]}
TWO = {**ONE, "people": ONE["people"] * 2}


def test_only_weak_human_evidence_adds_frames():
    assert not needs_second_look([EMPTY] * 3)
    assert needs_second_look([EMPTY, ONE, EMPTY])
    assert not needs_second_look([ONE, EMPTY, TWO])
    with pytest.raises(ValueError):
        needs_second_look([None] * 3)


def test_extra_frames_preserve_original_evidence():
    assert combine([10, 30, 50], [ONE] * 3, [0, 30], [TWO, EMPTY]) == {
        0: TWO,
        10: ONE,
        30: ONE,
        50: ONE,
    }
    with pytest.raises(ValueError):
        combine([10], [ONE], [0], [None])


def test_indexed_video_and_reordering(tmp_path):
    import os
    import shutil
    import subprocess
    from pathlib import Path

    pytest.importorskip("av")
    if not hasattr(os, "pread") or not shutil.which("ffmpeg"):
        pytest.skip("requires POSIX and FFmpeg")
    from surveillance.chronocam.indexed import sample

    for reorder in [0, 2]:
        path = tmp_path / f"sample-{reorder}.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:d=10:r=10",
                "-c:v",
                "libx264",
                "-g",
                "10",
                "-bf",
                str(reorder),
                str(path),
            ],
            check=True,
        )
        if reorder:
            with pytest.raises(ValueError):
                sample(path, tmp_path)
        else:
            duration, times, imgs = sample(path, tmp_path)
            assert duration == 10 and times == [1, 5, 8]
            assert all(Path(i).is_file() for i in imgs)

            original = imgs[0].read_bytes()
            with pytest.raises(FileExistsError):
                sample(path, tmp_path)
            with pytest.raises(ValueError):
                sample(path, tmp_path, prefix="../")
            assert imgs[0].read_bytes() == original
