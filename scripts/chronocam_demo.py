"""Generate a private synthetic example. No real camera folders are read."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    cli = argparse.ArgumentParser(description="生成合成录像并打开 ChronoCam 本机服务")
    cli.add_argument("--port", default=8788, type=int)
    cli.add_argument("--no-serve", action="store_true")
    args = cli.parse_args()
    base = Path(tempfile.mkdtemp(prefix="chronocam-demo-")).resolve()
    source = base / "source"
    work = base / "work"
    for i, (name, mode) in enumerate(
        [
            ("081200", "motion"),
            ("081212", "still"),
            ("081400", "sound"),
            ("081500", "end"),
            ("081512", "start"),
            ("081600", "still"),
        ]
    ):
        folder = source / ("摄像头 A" if i < 3 else "摄像头 B") / "20250101"
        folder.mkdir(parents=True, exist_ok=True)
        audio = (
            "sine=frequency=330:duration=12"
            if mode == "sound"
            else "anullsrc=r=16000:cl=mono:d=12"
        )
        filters = [
            "drawgrid=width=48:height=48:color=white@0.06",
            "drawbox=x=95:y=88:w=440:h=180:color=0x34576a:t=3",
        ]
        if mode in ("motion", "end", "start"):
            a, b = {"motion": (4, 6), "end": (10, 12), "start": (0, 3)}[mode]
            filters.append(
                f"drawbox=x=248:y=108:w=140:h=140:color=0x60d7bd:t=fill:enable='between(t,{a},{b})'"
            )
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-f",
                "lavfi",
                "-i",
                "color=c=0x183246:s=640x360:r=12:d=12",
                "-f",
                "lavfi",
                "-i",
                audio,
                "-vf",
                ",".join(filters),
                "-c:v",
                "libx264",
                "-g",
                "24",
                "-c:a",
                "aac",
                "-af",
                "volume=0.1",
                str(folder / (name + ".mp4")),
            ],
            check=True,
        )
    root = Path(__file__).resolve().parents[1]
    command = [sys.executable, "-m", "surveillance.chronocam"]
    print(f"合成演示目录 {base}", flush=True)
    subprocess.run(
        [
            *command,
            "scan",
            str(source),
            "--work",
            str(work),
            "--before",
            "3",
            "--after",
            "3",
            "--audio-db",
            "-48",
            "--dry-run",
        ],
        cwd=root,
        check=True,
    )
    if not args.no_serve:
        subprocess.run(
            [*command, "serve", "--work", str(work), "--port", str(args.port)],
            cwd=root,
            check=True,
        )


if __name__ == "__main__":
    main()
