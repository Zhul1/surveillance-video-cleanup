"""Create or reuse the project venv. Does not download videos or model weights."""

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="安装 ChronoCam 的 Python 环境并检查媒体工具"
    )
    parser.add_argument("--dev", action="store_true", help="同时安装 pytest 和 PyAV")
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - bootstrap can run on older Python
        parser.error("请安装 Python 3.11 或以上版本")
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            parser.error("请先安装 FFmpeg（含 ffprobe）并加入 PATH，参见 README")
        subprocess.run([name, "-version"], check=True, stdout=subprocess.DEVNULL)
    root = Path(__file__).resolve().parents[1]
    env = root / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.create(env, with_pip=True)
    subprocess.run(
        [
            python,
            "-c",
            "import sys; assert sys.version_info >= (3,11), 'Python >= 3.11 required'",
        ],
        check=True,
    )
    dep = "requirements-dev.txt" if args.dev else "requirements.txt"
    subprocess.run(
        [python, "-m", "pip", "install", "--disable-pip-version-check", "-r", dep],
        cwd=root,
        check=True,
    )
    subprocess.run(
        [python, "-m", "surveillance.chronocam", "--help"], cwd=root, check=True
    )
    print("安装完成。运行 scripts/chronocam_demo.py 可体验合成录像。")


if __name__ == "__main__":
    main()
