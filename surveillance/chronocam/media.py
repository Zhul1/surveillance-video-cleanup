"""Local-only FFmpeg decoding, OpenCV detection and stream-copy export."""

import hashlib
import json
import subprocess
import threading
import time
from contextlib import contextmanager
from functools import lru_cache

import cv2
import numpy as np

from surveillance.analysis.intervals import merged_intervals

# Reject playlists, network protocols and nested demuxers for camera inputs.
INPUT = [
    "-protocol_whitelist",
    "file,pipe",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,h264,hevc",
]
FF = [
    "ffmpeg",
    "-nostdin",
    "-v",
    "error",
    "-xerror",
    "-threads",
    "1",
    "-filter_threads",
    "1",
]


def probe(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            *INPUT,
            "-show_entries",
            "stream=codec_type,codec_name,duration,start_time:format=format_name",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        timeout=60,
        check=True,
    )
    data = json.loads(result.stdout)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = [s["codec_name"] for s in data["streams"] if s["codec_type"] == "audio"]
    return video, audio, data["format"]["format_name"]


@contextmanager
def decoded(path, options, output):
    with subprocess.Popen(
        [*FF, *options, *INPUT, "-i", str(path), *output, "pipe:1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        timer = threading.Timer(3600, process.kill)
        timer.start()
        try:
            yield process.stdout
            if process.wait() != 0:
                raise ValueError("解码异常")
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()


def audio_events(path, db):
    events = []
    with decoded(
        path, [], ["-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le"]
    ) as pipe:
        i = 0
        while chunk := pipe.read(8000):
            x = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768
            if np.mean(x * x) >= 10 ** (db / 10):
                events.append((i / 4, (i + 1) / 4))
            i += 1
    if not i:
        raise ValueError("音轨为空")
    return events


@lru_cache(maxsize=1)
def model(path, digest):
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("模型已变化")
    return cv2.dnn.readNetFromONNX(path)


def classify(output, confidence):
    # COCO YOLOv8 / YOLO11 detection head, no embedded NMS.
    if output.ndim != 3 or output.shape[0] != 1 or 84 not in output.shape[1:]:
        raise ValueError("需要 COCO 80 类 YOLO 检测输出")
    rows = output[0].T if output.shape[1] == 84 else output[0]
    if not rows.size or not np.isfinite(rows).all():
        raise ValueError("检测输出异常")
    return [
        name
        for i, name in ((0, "人物"), (14, "鸟"), (15, "猫"), (16, "狗"))
        if rows[:, i + 4].max() >= confidence
    ]


def detect(frame, cfg):
    net = model(cfg["yolo"], cfg["digest"])
    padded = cv2.copyMakeBorder(
        frame, 140, 140, 0, 0, cv2.BORDER_CONSTANT, value=(114,) * 3
    )
    net.setInput(cv2.dnn.blobFromImage(padded, 1 / 255, swapRB=True))
    return classify(net.forward(), cfg["confidence"])


def analyze(path, cfg):
    cv2.setNumThreads(1)
    video, audio, fmt = probe(path)
    fps = cfg["fps"]
    w, h = (640, 360) if cfg["yolo"] else (320, 180)
    x, y, right, bottom = [round(p * d) for p, d in zip(cfg["roi"], (w, h, w, h))]
    if x >= right or y >= bottom:
        raise ValueError("检测区域太小")
    options = ["-hwaccel", cfg["hw"]] if cfg["hw"] != "none" else []
    vf = f"fps={fps}:round=up,scale={w}:{h}:flags=area"
    hits, labels = [], set()
    first = previous = anchor = None
    count = 0
    with decoded(
        path,
        options,
        [
            "-map",
            "0:v:0",
            "-vf",
            vf,
            "-pix_fmt",
            "bgr24",
            "-threads",
            "1",
            "-f",
            "rawvideo",
        ],
    ) as pipe:
        while raw := pipe.read(w * h * 3):
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)
            gray = cv2.cvtColor(frame[y:bottom, x:right], cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (5, 5), 0)
            if previous is not None:
                delta = cv2.max(cv2.absdiff(gray, previous), cv2.absdiff(gray, anchor))
                if np.count_nonzero(delta >= cfg["delta"]) >= cfg["area"] * gray.size:
                    hits.append(((count - 1) / fps, (count + 1) / fps))
                    labels.add("运动")
                    anchor = gray
            else:
                anchor = gray
                first = (
                    cv2.resize(gray, (16, 9), interpolation=cv2.INTER_AREA)
                    .tobytes()
                    .hex()
                )
            if cfg["yolo"] and not labels.difference({"运动"}):
                labels.update(detect(frame, cfg))
            previous = gray
            count += 1
    duration = float(video.get("duration", 0))
    if not np.isfinite(duration) or duration < 0:
        raise ValueError("无效时长")
    if not count or (duration and abs(count / fps - duration) > 1 / fps + 0.05):
        raise ValueError("视频帧覆盖不足")
    known = duration > 0 and fmt not in ("h264", "hevc")
    duration = duration or count / fps
    whole = bool(labels.difference({"运动"}))
    if cfg["audio_db"] is not None and audio:
        sounds = audio_events(path, cfg["audio_db"])
        if sounds:
            labels.add("声音")
            # Audio offsets in unusual containers cannot be aligned safely.
            whole = True
            hits.extend(sounds)
    if whole:
        hits = [(0, duration)]
    starts, ends = merged_intervals(hits)
    last = cv2.resize(previous, (16, 9), interpolation=cv2.INTER_AREA).tobytes().hex()
    return {
        "first": first,
        "last": last,
        "raw": fmt in ("h264", "hevc"),
        "duration": duration,
        "known": known,
        "codec": video["codec_name"],
        "audio": audio,
        "frames": count,
        "labels": sorted(labels),
        "hits": list(zip(starts, ends)),
    }


def worker(root, device, row, cfg, retries):
    from .sources import verify

    started = time.monotonic()
    for attempt in range(retries + 1):
        try:
            path = verify(root, device, row)
            result = analyze(path, cfg)
            verify(root, device, row)
            return result, "", attempt + 1, time.monotonic() - started
        except (
            OSError,
            ValueError,
            KeyError,
            StopIteration,
            subprocess.SubprocessError,
            cv2.error,
        ) as exc:
            error = (
                str(exc)
                if type(exc) is ValueError
                and str(exc)
                in (
                    "解码异常",
                    "音轨为空",
                    "模型已变化",
                    "需要 COCO 80 类 YOLO 检测输出",
                    "检测输出异常",
                    "视频帧覆盖不足",
                    "挂载或源片已变化",
                )
                else type(exc).__name__
            )
            if attempt < retries:
                time.sleep(0.25 * 2**attempt)
    return {}, error, attempt + 1, time.monotonic() - started


def copy_clip(source, output, start, end, duration):
    video, audio, fmt = probe(source)
    if fmt in ("h264", "hevc"):
        # A raw elementary stream has no reliable seek index or container timestamps.
        import shutil

        with source.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        return None
    command = [*FF, "-n", *INPUT]
    if start > 0:
        command += ["-ss", f"{start:.6f}"]
    command += ["-i", str(source)]
    if end < duration:
        command += ["-t", f"{end - start:.6f}"]
    command += [
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c",
        "copy",
        "-avoid_negative_ts",
        "make_zero",
        str(output),
    ]
    subprocess.run(command, check=True, timeout=3600, capture_output=True)
    copied, tracks, _ = probe(output)
    if copied["codec_name"] != video["codec_name"] or tracks != audio:
        raise ValueError("导出轨道不一致")
    actual = copied.get("duration")
    if actual is not None and float(actual) + 0.1 < end - start:
        raise ValueError("导出片段未覆盖请求时长")
    return actual
