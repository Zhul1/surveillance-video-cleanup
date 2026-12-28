"""ChronoCam CLI. No source file mutations are exposed."""

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from . import pipeline
from .sources import absolute, check_separate, local, root_device
from .storage import artifact, connect, get, put


def parser():
    cli = argparse.ArgumentParser(
        prog="ChronoCam", description="本机录像整理与事件复核"
    )
    commands = cli.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("scan", "只读扫描并生成报告"),
        ("benchmark", "强制重新检测并计时"),
        ("resume", "重新盘点并续跑"),
        ("pause", "停止派发，完成在途文件"),
        ("export", "无损导出到工作目录"),
        ("serve", "打开本机复核服务"),
        ("status", "查看任务状态"),
    ]:
        cmd = commands.add_parser(name, help=help_text)
        if name in ("scan", "benchmark"):
            cmd.add_argument("root", type=Path, help="只读录像目录")
            cmd.add_argument(
                "--dry-run", action="store_true", help="默认行为，不生成视频"
            )
            cmd.add_argument(
                "--fps", type=int, choices=range(1, 31), default=4, metavar="1..30"
            )
            cmd.add_argument(
                "--roi",
                nargs=4,
                type=float,
                default=[0, 0, 1, 1],
                metavar=("X1", "Y1", "X2", "Y2"),
            )
            cmd.add_argument(
                "--delta", type=int, default=18, help="亮度变化阈值 1..255"
            )
            cmd.add_argument(
                "--area", type=float, default=0.003, help="变化像素占区域比例"
            )
            cmd.add_argument("--before", type=float, default=3)
            cmd.add_argument("--after", type=float, default=5)
            cmd.add_argument("--audio-db", type=float, help="启用声音检测，例如 -38")
            cmd.add_argument("--yolo", type=Path, help="本地 COCO YOLOv8/11 ONNX 文件")
            cmd.add_argument("--confidence", type=float, default=0.3)
            cmd.add_argument(
                "--hw", choices=["none", "videotoolbox", "d3d11va"], default="none"
            )
        if name in ("scan", "benchmark", "resume"):
            cmd.add_argument(
                "--workers", type=int, choices=range(1, 33), default=2, metavar="1..32"
            )
            cmd.add_argument("--retries", type=int, choices=range(6), default=1)
        cmd.add_argument("--work", type=Path, required=True, help="任务专用本机目录")
        if name == "serve":
            cmd.add_argument("--port", type=int, default=8788)
    return cli


def config(args, work):
    root = absolute(args.root)
    device = root_device(root)
    check_separate(root, work)
    x, y, r, b = args.roi
    if not (
        0 <= x < r <= 1
        and 0 <= y < b <= 1
        and round(x * 320) < round(r * 320)
        and round(y * 180) < round(b * 180)
        and 0 < args.area <= 1
        and 1 <= args.delta <= 255
        and 0 < args.confidence <= 1
        and 0 <= args.before <= 3600
        and 0 <= args.after <= 3600
        and (args.audio_db is None or -100 <= args.audio_db <= 0)
    ):
        raise ValueError("区域、灵敏度或时间参数无效")
    cfg = {
        key: vars(args)[key]
        for key in (
            "fps",
            "roi",
            "delta",
            "area",
            "before",
            "after",
            "audio_db",
            "confidence",
            "hw",
        )
    }
    cfg.update(root=str(root), device=device, version=2, yolo=None)
    if args.yolo:
        path = artifact(args.yolo)
        if path.suffix.lower() != ".onnx":
            raise ValueError("仅支持本地 ONNX 模型")
        with path.open("rb") as f:
            cfg.update(
                yolo=str(path), digest=hashlib.file_digest(f, "sha256").hexdigest()
            )
    return cfg


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        work = local(args.work)
        if args.action in ("scan", "benchmark", "resume", "export") and not all(
            shutil.which(p) for p in ("ffmpeg", "ffprobe")
        ):
            raise ValueError("请安装 ffmpeg 和 ffprobe 并加入 PATH")
        if args.action in ("scan", "benchmark", "resume"):
            if args.action == "resume":
                with closing(connect(work)) as db:
                    cfg = get(db, "config")
                if root_device(Path(cfg["root"])) != cfg["device"]:
                    raise ValueError("挂载已变化，请重新指定工作目录")
                if cfg["yolo"]:
                    with artifact(Path(cfg["yolo"])).open("rb") as f:
                        if (
                            hashlib.file_digest(f, "sha256").hexdigest()
                            != cfg["digest"]
                        ):
                            raise ValueError("模型已变化")
            else:
                cfg = config(args, work)
            status = pipeline.run(
                work, cfg, args.workers, args.retries, args.action == "benchmark"
            )
            print(json.dumps(status, ensure_ascii=False, indent=2))
            return 2 if status.get("failed") else 0
        if args.action == "export":
            print(f"已导出 {pipeline.export(work)} 个片段，原片未改动")
        elif args.action == "serve":
            from .web import serve

            serve(work, args.port)
        else:
            with closing(connect(work)) as db:
                if args.action == "pause":
                    put(db, "pause", True)
                    db.commit()
                    print("已请求暂停，等待在途录像完成")
                print(json.dumps(get(db, "status"), ensure_ascii=False, indent=2))
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        cli.error(
            str(exc)
            if isinstance(exc, ValueError)
            else type(exc).__name__ + "，请检查目录、媒体工具及工作空间"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
