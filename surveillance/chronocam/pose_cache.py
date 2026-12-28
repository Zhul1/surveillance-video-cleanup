"""Local Apple Vision second pass for an existing contact sheet batch."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from .sources import local
from .storage import artifact, atomic


def digest(path):
    with artifact(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def matches(path, image_sha, tool_sha):
    if not artifact(path).exists():
        return False
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, UnicodeError):
        return False
    return (
        isinstance(data, dict)
        and data.get("image_sha") == image_sha
        and data.get("tool_sha") == tool_sha
    )


def extract(work):
    base = local(work)
    binary = artifact(base / "highlights/pose")
    inputs = sorted(local(base / "audit").glob("*.jpg"))
    if not inputs:
        raise ValueError("未找到抽帧")
    out = local(base / "highlights/poses")
    out.mkdir(mode=0o700, exist_ok=True)
    tool_sha = digest(binary)
    images = {f: digest(f) for f in inputs}
    todo = [
        f for f in inputs if not matches(out / (f.stem + ".json"), images[f], tool_sha)
    ]
    for i in range(0, len(todo), 30):
        files = todo[i : i + 30]
        proc = subprocess.run(
            [binary, *files], capture_output=True, timeout=180, check=True
        )
        for f, line in zip(files, proc.stdout.splitlines(), strict=True):
            data = json.loads(line)
            if not data or digest(f) != images[f] or digest(binary) != tool_sha:
                raise ValueError("Vision 处理失败")
            with atomic(out / (f.stem + ".json")) as handle:
                json.dump(dict(data, image_sha=images[f], tool_sha=tool_sha), handle)
    print(len(inputs), "frames")


if __name__ == "__main__":
    extract(Path(sys.argv[1]))
