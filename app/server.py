#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import mimetypes
import os
import re
import stat
import shutil
import errno
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import parse_qs, urlparse


if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from surveillance.safety.paths import local_path, source_root
from surveillance.safety.policy import PROTECTED_KEYWORDS


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
VIDEO_EXTENSIONS = {
    ".3g2",
    ".3gp",
    ".264",
    ".asf",
    ".avi",
    ".dav",
    ".flv",
    ".h264",
    ".h265",
    ".hevc",
    ".m2ts",
    ".m4v",
    ".mjpeg",
    ".mjpg",
    ".mkv",
    ".mov",
    ".mp4",
    ".mpeg",
    ".mpg",
    ".mts",
    ".ts",
    ".vob",
    ".webm",
}
RECYCLE_DIR_NAME = ".nas-video-cleanup-trash"
IGNORE_DIR_NAMES = {"@eadir", "#recycle", RECYCLE_DIR_NAME}
# Allow camera containers only. A renamed playlist must not open other files.
MEDIA_INPUT = [
    "-protocol_whitelist", "file,pipe",
    "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,h264,hevc,"
                         "asf,flv,mjpeg,mpeg,mpegvideo,dhav",
]
STATIC_FRAME_WIDTH = 96
STATIC_FRAME_HEIGHT = 54
DATE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\d)(?P<stamp>20\d{12})(?!\d)"), "%Y%m%d%H%M%S"),
    (re.compile(r"(?<!\d)(?P<stamp>20\d{10})(?!\d)"), "%Y%m%d%H%M"),
    (re.compile(r"(?<!\d)(?P<stamp>20\d{8})(?!\d)"), "%Y%m%d%H"),
    (re.compile(r"(?<!\d)(?P<stamp>20\d{6})(?!\d)"), "%Y%m%d"),
]
SEPARATED_DATE_PATTERN = re.compile(
    r"(?<!\d)"
    r"(?P<year>20\d{2})[./_\- ]"
    r"(?P<month>0[1-9]|1[0-2])[./_\- ]"
    r"(?P<day>0[1-9]|[12]\d|3[01])"
    r"(?:[ T_@\-]+(?P<hour>[01]\d|2[0-3])"
    r"(?::|\.|_|-)?(?P<minute>[0-5]\d)?"
    r"(?::|\.|_|-)?(?P<second>[0-5]\d)?)?"
    r"(?!\d)"
)
DEVICE_SIGNATURES = {
    "Hikvision": ["hikvision", "海康", "ds-", "ch01"],
    "Dahua": ["dahua", "大华", ".dav"],
    "Uniview": ["uniview", "宇视"],
    "Reolink": ["reolink"],
    "EZVIZ": ["ezviz", "萤石"],
    "TP-Link/Tapo": ["tapo", "tplink", "tp-link"],
    "Eufy": ["eufy"],
    "Xiaomi/Mijia": ["xiaomi", "mijia", "米家", "小米"],
    "Ring": ["ring"],
    "Wyze": ["wyze"],
}
ORGANIZE_GRANULARITIES = {"day", "month"}
SIZE_OPERATORS = {"lte", "gte"}
MAX_RESPONSE_ENTRIES = 5000
ANALYZE_JOBS: dict[str, dict] = {}
ANALYZE_JOBS_LOCK = threading.Lock()
# Keep finished analysis jobs (including their sometimes large candidate
# results) bounded; the HTTP UI only polls the most recent job.
MAX_ANALYZE_JOBS = 20



@dataclass(frozen=True)
class CleanupOptions:
    threshold_mb: float = 1.0
    size_operator: str = "lte"
    use_size_filter: bool = True
    use_empty_filter: bool = True
    use_retention_filter: bool = False
    retention_days: int = 180
    use_static_filter: bool = False
    static_threshold: float = 2.0
    protected_keywords: list[str] | None = None
    extensions: set[str] | None = None
    organize_granularity: str = "day"


@dataclass
class VideoEntry:
    path: str
    size_bytes: int
    size_mb: float
    extension: str
    device_hint: str
    age_days: int
    modified_at: str
    inferred_date: str
    year: str
    month: str
    day: str
    suggested_folder: str
    needs_organize: bool
    is_protected: bool
    protect_reasons: list[str]
    is_match: bool
    match_reasons: list[str]
    static_score: float | None
    static_checked: bool
    age_seconds: float = 0.0
    snapshot: tuple[int, ...] = ()


def json_response(handler: BaseHTTPRequestHandler, payload: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def sanitize_folder(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("请输入文件夹路径")
    path = Path(raw_path).expanduser().absolute()
    if ".." in path.parts or any(part.casefold() in IGNORE_DIR_NAMES for part in path.parts):
        raise ValueError("此目录不允许扫描")
    if path.is_relative_to("/Volumes"):
        source_root(path)
    else:
        path = local_path(path)
    if not path.exists():
        raise ValueError("文件夹不存在")
    if not path.is_dir():
        raise ValueError("输入路径不是文件夹")
    return path


def choose_folder() -> dict:
    if sys.platform != "darwin":
        raise ValueError("当前只支持在 macOS 上选择目录")
    if shutil.which("osascript") is None:
        raise ValueError("找不到 osascript，无法打开目录选择器")

    proc = subprocess.run(
        ["osascript", "-e", 'POSIX path of (choose folder with prompt "选择视频目录")'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=600,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        if "-128" in stderr or "User canceled" in stderr or not stderr:
            raise ValueError("已取消选择目录")
        raise ValueError(f"无法打开目录选择器: {stderr}")
    folder = sanitize_folder(proc.stdout.strip())
    return {"folder": str(folder)}


def _validate_video_file(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("请提供视频文件路径")
    path = Path(raw_path).expanduser().absolute()
    if ".." in path.parts or any(part.casefold() in IGNORE_DIR_NAMES for part in path.parts):
        raise ValueError("此路径不允许访问")
    if path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("仅支持访问视频文件")
    path = sanitize_folder(str(path.parent)) / path.name
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_dev != path.parent.stat().st_dev:
        raise ValueError("无效的视频文件")
    return path


def _snapshot(info: os.stat_result) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def _scanned_video(media_id: str) -> tuple[Path, tuple[int, ...]]:
    """Only a retained job can resolve a browser reference to a source file."""
    if not isinstance(media_id, str):
        raise ValueError("视频引用无效")
    job_id, _, key = media_id.partition(".")
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        record = job and job.get("media", {}).get(key)
    if not record:
        raise ValueError("视频未扫描或任务已过期，请重新分析")
    path, expected = record
    if not path.is_relative_to(job["folder"]):
        raise ValueError("视频超出扫描范围")
    path = _validate_video_file(str(path))
    if _snapshot(path.lstat()) != expected:
        raise ValueError("视频已变化，请重新分析")
    return path, expected


def reveal_file(media_id: str) -> dict:
    file_path, _ = _scanned_video(media_id)
    if sys.platform == "darwin":
        command = ["open", "-R", str(file_path)]
    elif sys.platform.startswith("linux"):
        command = ["xdg-open", str(file_path.parent)]
    elif sys.platform.startswith("win"):
        command = ["explorer", "/select,", str(file_path)]
    else:
        raise ValueError("当前系统不支持定位文件")
    if shutil.which(command[0]) is None:
        raise ValueError(f"找不到 {command[0]}，无法定位文件")
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    return {"revealed": str(file_path)}


def open_video_file(media_id: str) -> dict:
    file_path, _ = _scanned_video(media_id)
    if sys.platform == "darwin":
        command = ["open", str(file_path)]
    elif sys.platform.startswith("linux"):
        command = ["xdg-open", str(file_path)]
    elif sys.platform.startswith("win"):
        command = ["explorer", str(file_path)]
    else:
        raise ValueError("当前系统不支持打开文件")
    if shutil.which(command[0]) is None:
        raise ValueError(f"找不到 {command[0]}，无法打开文件")
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    return {"opened": str(file_path)}


def open_folder(raw_path: str) -> dict:
    folder = sanitize_folder(raw_path)
    if sys.platform == "darwin":
        command = ["open", str(folder)]
    elif sys.platform.startswith("linux"):
        command = ["xdg-open", str(folder)]
    elif sys.platform.startswith("win"):
        command = ["explorer", str(folder)]
    else:
        raise ValueError("当前系统不支持打开目录")
    if shutil.which(command[0]) is None:
        raise ValueError(f"找不到 {command[0]}，无法打开目录")
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    return {"opened": str(folder)}


def normalize_extensions(raw_extensions: object | None = None) -> set[str]:
    if raw_extensions is None:
        return set(VIDEO_EXTENSIONS)
    if isinstance(raw_extensions, str):
        chunks = re.split(r"[\s,;，；]+", raw_extensions)
    elif isinstance(raw_extensions, list):
        chunks = [str(item) for item in raw_extensions]
    else:
        raise ValueError("视频格式列表无效")
    extensions = set()
    for chunk in chunks:
        item = chunk.strip().lower()
        if not item:
            continue
        if not item.startswith("."):
            item = f".{item}"
        if item not in VIDEO_EXTENSIONS:
            raise ValueError(f"视频格式无效: {chunk}")
        extensions.add(item)
    if not extensions:
        raise ValueError("至少保留一种视频格式")
    return extensions


def normalize_keywords(raw_keywords: object | None) -> list[str]:
    if raw_keywords is None:
        return list(PROTECTED_KEYWORDS)
    if isinstance(raw_keywords, str):
        chunks = re.split(r"[\n,;，；]+", raw_keywords)
    elif isinstance(raw_keywords, list):
        chunks = [str(item) for item in raw_keywords]
    else:
        raise ValueError("保护关键词格式无效")
    keywords = []
    seen = set()
    for chunk in chunks:
        item = chunk.strip()
        key = item.casefold()
        if item and key not in seen:
            keywords.append(item)
            seen.add(key)
    return keywords


def default_cleanup_options(**overrides) -> CleanupOptions:
    data = {
        "protected_keywords": list(PROTECTED_KEYWORDS),
        "extensions": set(VIDEO_EXTENSIONS),
    }
    data.update(overrides)
    return CleanupOptions(**data)


def iter_videos(
    base_dir: Path,
    extensions: set[str] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> Iterable[Path]:
    allowed_extensions = extensions or VIDEO_EXTENSIONS
    if base_dir.is_symlink() or any(part.casefold() in IGNORE_DIR_NAMES for part in base_dir.parts):
        raise ValueError("此目录不允许扫描")
    device = base_dir.stat().st_dev
    stack = [base_dir]
    checked = 0
    while stack:
        if should_stop and should_stop():
            return
        current_dir = stack.pop()
        # Recheck pending directories after collection. Never report incomplete
        # scans as successful when a drive disconnects or access is denied.
        # /var and /private/var can name the same local macOS directory.
        if sanitize_folder(str(current_dir)).stat().st_dev != device:
            raise ValueError("扫描目录已变化")
        with os.scandir(current_dir) as it:
            subdirs: list[Path] = []
            for entry in it:
                checked += 1
                if should_stop and checked % 50 == 0 and should_stop():
                    return
                if entry.name.casefold() in IGNORE_DIR_NAMES:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.stat(follow_symlinks=False).st_dev == device:
                        subdirs.append(Path(entry.path))
                elif Path(entry.name).suffix.casefold() in allowed_extensions:
                    info = entry.stat(follow_symlinks=False)
                    if info.st_dev == device and info.st_nlink == 1 and stat.S_ISREG(info.st_mode):
                        yield Path(entry.path)
            stack.extend(sorted(subdirs, reverse=True))


def parse_datetime_from_text(text: str) -> datetime | None:
    for pattern, fmt in DATE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                return datetime.strptime(match.group("stamp"), fmt)
            except ValueError:
                continue
    for match in SEPARATED_DATE_PATTERN.finditer(text):
        try:
            return datetime(
                int(match.group("year")),
                int(match.group("month")),
                int(match.group("day")),
                int(match.group("hour") or 0),
                int(match.group("minute") or 0),
                int(match.group("second") or 0),
            )
        except ValueError:
            continue
    return None


def infer_date_from_path(path: Path, mtime: float | None = None) -> datetime:
    candidates = [path.name, *path.parts[::-1], path.as_posix()]
    for chunk in candidates:
        parsed = parse_datetime_from_text(chunk)
        if parsed is not None:
            return parsed
    return datetime.fromtimestamp(path.stat().st_mtime if mtime is None else mtime)


def destination_folder_for(base_dir: Path, dt: datetime, granularity: str = "day") -> Path:
    year = dt.strftime("%Y")
    month = dt.strftime("%Y%m")
    if granularity == "month":
        return base_dir / year / month
    if granularity != "day":
        raise ValueError("整理粒度无效")
    day = dt.strftime("%Y%m%d")
    return base_dir / year / month / day


def day_folder_for(base_dir: Path, dt: datetime) -> Path:
    return destination_folder_for(base_dir, dt, "day")


def device_hint_for(path: Path) -> str:
    text = path.as_posix().casefold()
    for label, signatures in DEVICE_SIGNATURES.items():
        if any(signature.casefold() in text for signature in signatures):
            return label
    return "通用"


def protection_reasons_for(path: Path, keywords: list[str]) -> list[str]:
    text = path.as_posix().casefold()
    # Caller-supplied keywords extend the built-in protections.
    combined = dict.fromkeys([*PROTECTED_KEYWORDS, *keywords])
    return [keyword for keyword in combined if keyword.casefold() in text]


def ffmpeg_tools_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


CURRENT_ANALYZE_JOB_ID = threading.local()


def run_job_subprocess(command: list[str], *, timeout: int, text: bool = False) -> subprocess.CompletedProcess:
    job_id = getattr(CURRENT_ANALYZE_JOB_ID, "job_id", None)
    if not job_id:
        return subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=text,
            timeout=timeout,
        )
    empty = "" if text else b""
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        if job is not None and job.get("control") == "stop":
            return subprocess.CompletedProcess(command, -1, empty, empty)
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
    )
    terminate_now = False
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        if job is not None and job.get("control") == "stop":
            terminate_now = True
        elif job is not None:
            job["active_proc"] = proc
    if terminate_now:
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    finally:
        with ANALYZE_JOBS_LOCK:
            job = ANALYZE_JOBS.get(job_id)
            if job is not None and job.get("active_proc") is proc:
                job["active_proc"] = None
    return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)


def probe_duration(path: Path) -> float | None:
    proc = run_job_subprocess(
        [
            "ffprobe",
            *MEDIA_INPUT,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        timeout=10,
        text=True,
    )
    if proc.returncode != 0:
        return None
    try:
        duration = float(proc.stdout.strip())
    except ValueError:
        return None
    return duration if duration > 0 else None


def probe_frame_count(path: Path) -> int | None:
    proc = run_job_subprocess(
        [
            "ffprobe",
            *MEDIA_INPUT,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,nb_frames",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        timeout=15,
        text=True,
    )
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        if line.isdigit():
            count = int(line)
            if count > 0:
                return count
    return None


def frame_filter(prefix: str = "") -> str:
    scale_filter = (
        f"scale={STATIC_FRAME_WIDTH}:{STATIC_FRAME_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={STATIC_FRAME_WIDTH}:{STATIC_FRAME_HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
        "format=rgb24"
    )
    return f"{prefix}{scale_filter}"


def read_frame_from_command(command: list[str]) -> bytes | None:
    proc = run_job_subprocess(
        command,
        timeout=20,
    )
    expected_size = STATIC_FRAME_WIDTH * STATIC_FRAME_HEIGHT * 3
    if proc.returncode != 0 or len(proc.stdout) != expected_size:
        return None
    return proc.stdout


def read_video_frame_at_time(path: Path, seconds: float) -> bytes | None:
    return read_frame_from_command(
        [
            "ffmpeg",
            "-nostdin",
            *MEDIA_INPUT,
            "-v",
            "error",
            "-ss",
            f"{max(0.0, seconds):.3f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            frame_filter(),
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )


def read_video_frame_by_number(path: Path, frame_number: int) -> bytes | None:
    return read_frame_from_command(
        [
            "ffmpeg",
            "-nostdin",
            *MEDIA_INPUT,
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            frame_filter(f"select=eq(n\\,{max(0, frame_number)}),"),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )


def read_video_frame(path: Path, seconds: float) -> bytes | None:
    return read_video_frame_at_time(path, seconds)


def read_last_video_frame(path: Path) -> bytes | None:
    expected_size = STATIC_FRAME_WIDTH * STATIC_FRAME_HEIGHT * 3
    proc = run_job_subprocess(
        [
            "ffmpeg",
            "-nostdin",
            *MEDIA_INPUT,
            "-v",
            "error",
            "-sseof",
            "-1.0",
            "-i",
            str(path),
            "-vf",
            frame_filter(),
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        timeout=20,
    )
    if proc.returncode == 0 and len(proc.stdout) >= expected_size:
        remainder = len(proc.stdout) % expected_size
        end = len(proc.stdout) - remainder
        if end >= expected_size:
            return proc.stdout[end - expected_size : end]
    return None


def read_first_last_frames(path: Path) -> tuple[bytes | None, bytes | None]:
    first = read_video_frame_at_time(path, 0.0)
    if first is None:
        return None, None
    last = read_last_video_frame(path)
    if last is not None:
        return first, last
    duration = probe_duration(path)
    if duration is None:
        return first, None
    return first, read_video_frame_at_time(path, max(0.0, duration - 0.5))


def mean_abs_difference(left: bytes, right: bytes) -> float:
    if len(left) != len(right):
        raise ValueError("frame sizes differ")
    if not left:
        return 0.0
    total = sum(abs(a - b) for a, b in zip(left, right))
    return total / len(left)


def static_frame_score(path: Path) -> float | None:
    first, last = read_first_last_frames(path)
    if first is None or last is None:
        return None
    return mean_abs_difference(first, last)


def age_days_for(modified_at: float, now: datetime | None = None) -> int:
    current = now or datetime.now()
    age = current - datetime.fromtimestamp(modified_at)
    return max(0, age.days)


def build_entry(
    base_dir: Path,
    path: Path,
    threshold_bytes: int,
    use_size_filter: bool,
    use_static_filter: bool,
    static_threshold: float,
    options: CleanupOptions | None = None,
) -> VideoEntry:
    if options is None:
        options = default_cleanup_options(
            threshold_mb=threshold_bytes / (1024 * 1024),
            use_size_filter=use_size_filter,
            use_static_filter=use_static_filter,
            static_threshold=static_threshold,
        )
    threshold_bytes = int(options.threshold_mb * 1024 * 1024)
    size_operator = options.size_operator if options.size_operator in SIZE_OPERATORS else "lte"
    use_size_filter = options.use_size_filter
    use_static_filter = options.use_static_filter
    static_threshold = options.static_threshold
    if not path.is_relative_to(base_dir):
        raise ValueError("视频超出扫描范围")
    stat_info = path.lstat()
    if not stat.S_ISREG(stat_info.st_mode) or stat_info.st_nlink != 1:
        raise ValueError("视频已变化，请重新分析")
    dt = infer_date_from_path(path, stat_info.st_mtime)
    target_dir = destination_folder_for(base_dir, dt, options.organize_granularity)
    # The preview compares names only. Never traverse a proposed target.
    needs_organize = path.parent != target_dir
    match_reasons = []
    protect_reasons = protection_reasons_for(path, options.protected_keywords or [])
    static_score = None
    static_checked = False
    if options.use_empty_filter and stat_info.st_size == 0:
        match_reasons.append("empty")
    if use_size_filter and stat_info.st_size > 0:
        if size_operator == "gte":
            if stat_info.st_size >= threshold_bytes:
                match_reasons.append("size")
        else:
            if stat_info.st_size <= threshold_bytes:
                match_reasons.append("size")
    age_seconds = (datetime.now() - datetime.fromtimestamp(stat_info.st_mtime)).total_seconds()
    if options.use_retention_filter and age_seconds > options.retention_days * 86400:
        match_reasons.append("old")
    if use_static_filter and not protect_reasons:
        static_checked = True
        _validate_video_file(str(path))
        static_score = static_frame_score(path)
        if static_score is None:
            protect_reasons.append("读帧失败")
        if static_score is not None and static_score <= static_threshold:
            match_reasons.append("static")
    if protect_reasons:
        match_reasons = []

    return VideoEntry(
        path=str(path),
        size_bytes=stat_info.st_size,
        size_mb=round(stat_info.st_size / (1024 * 1024), 3),
        extension=path.suffix.lower(),
        device_hint=device_hint_for(path),
        age_days=age_days_for(stat_info.st_mtime),
        modified_at=datetime.fromtimestamp(stat_info.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        inferred_date=dt.strftime("%Y-%m-%d"),
        year=dt.strftime("%Y"),
        month=dt.strftime("%Y%m"),
        day=dt.strftime("%Y%m%d"),
        suggested_folder=str(target_dir),
        needs_organize=needs_organize,
        is_protected=bool(protect_reasons),
        protect_reasons=protect_reasons,
        is_match=bool(match_reasons),
        match_reasons=match_reasons,
        static_score=static_score,
        static_checked=static_checked,
        age_seconds=age_seconds,
        snapshot=_snapshot(stat_info),
    )


def analyze_folder(
    base_dir: Path,
    threshold_mb: float,
    use_size_filter: bool = True,
    use_static_filter: bool = False,
    static_threshold: float = 2.0,
    use_empty_filter: bool = True,
    use_retention_filter: bool = False,
    retention_days: int = 180,
    protected_keywords: list[str] | None = None,
    extensions: set[str] | None = None,
    organize_granularity: str = "day",
    size_operator: str = "lte",
) -> dict:
    if size_operator not in SIZE_OPERATORS:
        raise ValueError("大小比较方向无效")
    options = default_cleanup_options(
        threshold_mb=threshold_mb,
        size_operator=size_operator,
        use_size_filter=use_size_filter,
        use_empty_filter=use_empty_filter,
        use_retention_filter=use_retention_filter,
        retention_days=retention_days,
        use_static_filter=use_static_filter,
        static_threshold=static_threshold,
        protected_keywords=list(PROTECTED_KEYWORDS) if protected_keywords is None else protected_keywords,
        extensions=extensions or set(VIDEO_EXTENSIONS),
        organize_granularity=organize_granularity,
    )
    return analyze_folder_with_options(base_dir, options)


def analyze_folder_with_options(base_dir: Path, options: CleanupOptions) -> dict:
    threshold_bytes = int(options.threshold_mb * 1024 * 1024)
    if options.use_static_filter and not ffmpeg_tools_available():
        raise ValueError("首尾帧检测需要安装 ffmpeg 和 ffprobe")
    entries = analyze_entries(
        base_dir,
        list(iter_videos(base_dir, options.extensions)),
        threshold_bytes,
        options.use_size_filter,
        options.use_static_filter,
        options.static_threshold,
        options=options,
    )
    return format_analysis_result(
        base_dir,
        options,
        entries,
    )


def analyze_entries(
    base_dir: Path,
    video_paths: list[Path],
    threshold_bytes: int,
    use_size_filter: bool,
    use_static_filter: bool,
    static_threshold: float,
    options: CleanupOptions | None = None,
    progress_callback=None,
) -> list[VideoEntry]:
    if options is None:
        options = default_cleanup_options(
            threshold_mb=threshold_bytes / (1024 * 1024),
            use_size_filter=use_size_filter,
            use_static_filter=use_static_filter,
            static_threshold=static_threshold,
        )
    entries = []
    for index, path in enumerate(video_paths, 1):
        entry = build_entry(
            base_dir,
            path,
            threshold_bytes,
            use_size_filter,
            use_static_filter,
            static_threshold,
            options,
        )
        entries.append(entry)
        if progress_callback:
            progress_callback(index, path, entry)
    entries.sort(key=lambda item: item.path)
    return entries


def _compute_diagnostics(entries: list[VideoEntry]) -> dict:
    if not entries:
        return {
            "size_min_mb": 0.0,
            "size_median_mb": 0.0,
            "size_max_mb": 0.0,
            "size_total_mb": 0.0,
            "unmatched_count": 0,
            "protected_keyword_hits": {},
            "size_buckets": [],
        }
    sizes_mb = sorted(entry.size_bytes / (1024 * 1024) for entry in entries)
    mid = len(sizes_mb) // 2
    median_mb = sizes_mb[mid] if len(sizes_mb) % 2 == 1 else (sizes_mb[mid - 1] + sizes_mb[mid]) / 2.0
    keyword_hits: dict[str, int] = {}
    unmatched = 0
    buckets = [
        {"key": "empty", "label": "0 B", "count": 0},
        {"key": "under_1", "label": "< 1 MB", "count": 0},
        {"key": "1_to_5", "label": "1–5 MB", "count": 0},
        {"key": "5_to_20", "label": "5–20 MB", "count": 0},
        {"key": "20_to_100", "label": "20–100 MB", "count": 0},
        {"key": "over_100", "label": "≥ 100 MB", "count": 0},
    ]
    for entry in entries:
        if entry.is_protected:
            for kw in entry.protect_reasons:
                keyword_hits[kw] = keyword_hits.get(kw, 0) + 1
        elif not entry.is_match:
            unmatched += 1
        mb = entry.size_bytes / (1024 * 1024)
        if entry.size_bytes == 0:
            buckets[0]["count"] += 1
        elif mb < 1.0:
            buckets[1]["count"] += 1
        elif mb < 5.0:
            buckets[2]["count"] += 1
        elif mb < 20.0:
            buckets[3]["count"] += 1
        elif mb < 100.0:
            buckets[4]["count"] += 1
        else:
            buckets[5]["count"] += 1
    sorted_hits = dict(sorted(keyword_hits.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "size_min_mb": round(sizes_mb[0], 2),
        "size_median_mb": round(median_mb, 2),
        "size_max_mb": round(sizes_mb[-1], 2),
        "size_total_mb": round(sum(sizes_mb), 2),
        "unmatched_count": unmatched,
        "protected_keyword_hits": sorted_hits,
        "size_buckets": [b for b in buckets if b["count"] > 0],
    }


def format_analysis_result(
    base_dir: Path,
    options: CleanupOptions,
    entries: list[VideoEntry],
    total_video_count: int | None = None,
) -> dict:
    job_id = getattr(CURRENT_ANALYZE_JOB_ID, "job_id", None)
    media = {}

    def serialize(entry: VideoEntry, index: int) -> dict:
        row = asdict(entry)
        snapshot = row.pop("snapshot")
        if job_id:
            media[str(index)] = (Path(entry.path), snapshot)
            row["media_id"] = f"{job_id}.{index}"
        return row

    matches = []
    serialized_entries = []
    match_count = match_bytes = 0
    for index, entry in enumerate(entries):
        if entry.is_match:
            match_count += 1
            match_bytes += entry.size_bytes
        if index < MAX_RESPONSE_ENTRIES:
            row = serialize(entry, index)
            serialized_entries.append(row)
            if entry.is_match:
                matches.append(row)
        elif entry.is_match and len(matches) < MAX_RESPONSE_ENTRIES:
            matches.append(serialize(entry, index))
    if job_id:
        update_analyze_job(job_id, media=media)
    entries_truncated = len(entries) > MAX_RESPONSE_ENTRIES
    organize_count = sum(1 for entry in entries if entry.needs_organize and not entry.is_protected)
    protected_count = sum(1 for entry in entries if entry.is_protected)
    total_size = sum(entry.size_bytes for entry in entries)
    video_count = len(entries) if total_video_count is None else total_video_count
    reason_counts: dict[str, int] = {}
    extension_counts: dict[str, int] = {}
    for entry in entries:
        extension_counts[entry.extension] = extension_counts.get(entry.extension, 0) + 1
        for reason in entry.match_reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
    return {
        "folder": str(base_dir),
        "options": {
            "threshold_mb": options.threshold_mb,
            "size_operator": options.size_operator,
            "use_size_filter": options.use_size_filter,
            "use_empty_filter": options.use_empty_filter,
            "use_retention_filter": options.use_retention_filter,
            "retention_days": options.retention_days,
            "use_static_filter": options.use_static_filter,
            "static_threshold": options.static_threshold,
            "protected_keywords": list(dict.fromkeys([*PROTECTED_KEYWORDS, *(options.protected_keywords or [])])),
            "extensions": sorted(options.extensions or []),
            "organize_granularity": options.organize_granularity,
        },
        "threshold_mb": options.threshold_mb,
        "size_operator": options.size_operator,
        "use_size_filter": options.use_size_filter,
        "use_static_filter": options.use_static_filter,
        "static_threshold": options.static_threshold,
        "summary": {
            "video_count": video_count,
            "analyzed_count": len(entries),
            "match_count": match_count,
            "organize_count": organize_count,
            "protected_count": protected_count,
            "total_size_gb": round(total_size / (1024 * 1024 * 1024), 2),
            "match_size_gb": round(match_bytes / (1024 * 1024 * 1024), 2),
            "reason_counts": reason_counts,
            "extension_counts": dict(sorted(extension_counts.items())),
        },
        "diagnostics": _compute_diagnostics(entries),
        "matches": matches,
        "entries": serialized_entries,
        "entries_truncated": entries_truncated,
        "dry_run": True,
        "executable": False,
    }


def job_payload(job: dict) -> dict:
    elapsed = round((job.get("finished_at") or time.monotonic()) - job["started_at"], 1)
    total = job.get("total", 0)
    processed = job.get("processed", 0)
    return {
        "job_id": job["job_id"],
        "state": job["state"],
        "phase": job["phase"],
        "folder": job["folder"],
        "processed": processed,
        "total": total,
        "remaining": max(total - processed, 0),
        "match_count": job.get("match_count", 0),
        "protected_count": job.get("protected_count", 0),
        "current_path": job.get("current_path", ""),
        "elapsed_seconds": elapsed,
        "error": job.get("error", ""),
        "result": job.get("result"),
        "control": job.get("control", "run"),
    }


def update_analyze_job(job_id: str, **changes) -> None:
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        if not job:
            return
        job.update(changes)


def get_analyze_job(job_id: str) -> dict:
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        if not job:
            raise ValueError("分析任务不存在")
        return job_payload(job)


def prune_analyze_jobs() -> None:
    """Drop the oldest finished jobs so ANALYZE_JOBS stays bounded."""
    with ANALYZE_JOBS_LOCK:
        if len(ANALYZE_JOBS) <= MAX_ANALYZE_JOBS:
            return
        finished = sorted(
            ((job.get("finished_at") or 0.0, job_id) for job_id, job in ANALYZE_JOBS.items() if job.get("finished_at") is not None),
            key=lambda item: item[0],
        )
        # Running jobs must not evict a just-finished job before its first poll.
        excess = max(0, len(finished) - MAX_ANALYZE_JOBS)
        for _, job_id in finished[:excess]:
            ANALYZE_JOBS.pop(job_id, None)


def control_analyze_job(job_id: str, action: str) -> dict:
    if action not in {"pause", "resume", "stop"}:
        raise ValueError("分析控制命令无效")
    active_proc = None
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        if not job:
            raise ValueError("分析任务不存在")
        if job["state"] in {"done", "error", "stopping", "stopped"}:
            return job_payload(job)
        if action == "pause":
            job["control"] = "pause"
            if job["state"] not in {"paused", "pause_requested"}:
                job["state"] = "pause_requested"
                job["phase"] = "pausing"
        elif action == "resume":
            job["control"] = "run"
            job["state"] = "running"
            job["phase"] = "analyzing"
        else:
            job["control"] = "stop"
            job["state"] = "stopping"
            job["phase"] = "stopping"
            active_proc = job.get("active_proc")
        payload = job_payload(job)
    if active_proc is not None and active_proc.poll() is None:
        try:
            active_proc.terminate()
        except OSError:
            pass
    return payload


def is_analyze_stopped(job_id: str) -> bool:
    with ANALYZE_JOBS_LOCK:
        job = ANALYZE_JOBS.get(job_id)
        return job is None or job.get("control") == "stop"


def wait_for_analyze_control(job_id: str) -> str:
    while True:
        with ANALYZE_JOBS_LOCK:
            job = ANALYZE_JOBS.get(job_id)
            if not job:
                return "stop"
            control = job.get("control", "run")
            if control == "stop":
                return "stop"
            if control == "pause":
                job["state"] = "paused"
                job["phase"] = "paused"
            else:
                if job["state"] == "paused":
                    job["state"] = "running"
                    job["phase"] = "analyzing"
                return "run"
        time.sleep(0.2)


def run_analyze_job(
    job_id: str,
    base_dir: Path,
    threshold_mb: float,
    use_size_filter: bool,
    use_static_filter: bool,
    static_threshold: float,
    options: CleanupOptions | None = None,
) -> None:
    CURRENT_ANALYZE_JOB_ID.job_id = job_id
    try:
        if options is None:
            options = default_cleanup_options(
                threshold_mb=threshold_mb,
                use_size_filter=use_size_filter,
                use_static_filter=use_static_filter,
                static_threshold=static_threshold,
            )
        if options.use_static_filter and not ffmpeg_tools_available():
            raise ValueError("首尾帧检测需要安装 ffmpeg 和 ffprobe")
        threshold_bytes = int(options.threshold_mb * 1024 * 1024)
        update_analyze_job(job_id, state="running", phase="collecting", current_path="")
        video_paths: list[Path] = []
        stopped = False
        for path in iter_videos(
            base_dir,
            options.extensions,
            should_stop=lambda: is_analyze_stopped(job_id),
        ):
            if is_analyze_stopped(job_id):
                stopped = True
                break
            video_paths.append(path)
            if len(video_paths) == 1 or len(video_paths) % 50 == 0:
                update_analyze_job(job_id, total=len(video_paths), current_path=str(path))
        if not stopped and is_analyze_stopped(job_id):
            stopped = True
        entries: list[VideoEntry] = []

        if not stopped:
            update_analyze_job(job_id, phase="analyzing", total=len(video_paths), processed=0)
            for index, path in enumerate(video_paths, 1):
                if wait_for_analyze_control(job_id) == "stop":
                    stopped = True
                    break
                entry = build_entry(
                    base_dir,
                    path,
                    threshold_bytes,
                    options.use_size_filter,
                    options.use_static_filter,
                    options.static_threshold,
                    options,
                )
                with ANALYZE_JOBS_LOCK:
                    job = ANALYZE_JOBS.get(job_id)
                    if not job:
                        return
                    if job.get("control") == "stop":
                        stopped = True
                        break
                    entries.append(entry)
                    job["processed"] = index
                    job["current_path"] = str(path)
                    if entry.is_match:
                        job["match_count"] = job.get("match_count", 0) + 1
                    if entry.is_protected:
                        job["protected_count"] = job.get("protected_count", 0) + 1
        entries.sort(key=lambda item: item.path)
        result = format_analysis_result(
            base_dir,
            options,
            entries,
            total_video_count=len(video_paths),
        )
        if stopped:
            update_analyze_job(
                job_id,
                state="stopped",
                total=len(video_paths),
                phase="stopped",
                current_path="",
                match_count=result["summary"]["match_count"],
                result=result,
                finished_at=time.monotonic(),
            )
            return
        update_analyze_job(
            job_id,
            state="done",
            phase="done",
            processed=len(video_paths),
            total=len(video_paths),
            current_path="",
            match_count=result["summary"]["match_count"],
            result=result,
            finished_at=time.monotonic(),
        )
    except Exception as exc:
        update_analyze_job(job_id, state="error", phase="error", error=str(exc), current_path="", finished_at=time.monotonic())
    finally:
        CURRENT_ANALYZE_JOB_ID.job_id = None
        prune_analyze_jobs()


def start_analyze_job(
    base_dir: Path,
    threshold_mb: float,
    use_size_filter: bool,
    use_static_filter: bool,
    static_threshold: float,
    options: CleanupOptions | None = None,
) -> dict:
    if options is None:
        options = default_cleanup_options(
            threshold_mb=threshold_mb,
            use_size_filter=use_size_filter,
            use_static_filter=use_static_filter,
            static_threshold=static_threshold,
        )
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "state": "queued",
        "phase": "queued",
        "folder": str(base_dir),
        "processed": 0,
        "total": 0,
        "match_count": 0,
        "current_path": "",
        "error": "",
        "result": None,
        "control": "run",
        "started_at": time.monotonic(),
    }
    with ANALYZE_JOBS_LOCK:
        ANALYZE_JOBS[job_id] = job
    prune_analyze_jobs()
    thread = threading.Thread(
        target=run_analyze_job,
        args=(job_id, base_dir, threshold_mb, use_size_filter, use_static_filter, static_threshold, options),
        daemon=True,
    )
    thread.start()
    return job_payload(job)


def parse_analyze_payload(payload: dict) -> tuple[Path, CleanupOptions]:
    base_dir = sanitize_folder(payload.get("folder", ""))
    threshold_mb = float(payload.get("threshold_mb", 1.0))
    size_operator = str(payload.get("size_operator", "lte")).strip().lower()
    use_size_filter = bool(payload.get("use_size_filter", True))
    use_empty_filter = bool(payload.get("use_empty_filter", True))
    use_retention_filter = bool(payload.get("use_retention_filter", False))
    retention_days = int(payload.get("retention_days", 180))
    use_static_filter = bool(payload.get("use_static_filter", False))
    static_threshold = float(payload.get("static_threshold", 2.0))
    protected_keywords = normalize_keywords(payload.get("protected_keywords"))
    extensions = normalize_extensions(payload.get("extensions"))
    organize_granularity = str(payload.get("organize_granularity", "day"))
    if not math.isfinite(threshold_mb * 1024 * 1024) or threshold_mb <= 0:
        raise ValueError("阈值必须大于 0")
    if size_operator not in SIZE_OPERATORS:
        raise ValueError("大小比较方向无效")
    if retention_days <= 0:
        raise ValueError("保留天数必须大于 0")
    if not math.isfinite(static_threshold) or static_threshold < 0:
        raise ValueError("静态差异阈值不能小于 0")
    if organize_granularity not in ORGANIZE_GRANULARITIES:
        raise ValueError("整理粒度无效")
    return base_dir, CleanupOptions(
        threshold_mb=threshold_mb,
        size_operator=size_operator,
        use_size_filter=use_size_filter,
        use_empty_filter=use_empty_filter,
        use_retention_filter=use_retention_filter,
        retention_days=retention_days,
        use_static_filter=use_static_filter,
        static_threshold=static_threshold,
        protected_keywords=protected_keywords,
        extensions=extensions,
        organize_granularity=organize_granularity,
    )


BATCH_GUIDE = "docs/guides/batches.md"


def organize_folder(
    base_dir: Path,
    granularity: str = "day",
    extensions: set[str] | None = None,
    protected_keywords: list[str] | None = None,
) -> dict:
    """Preview possible destinations. This service never writes a plan or moves files."""
    if granularity not in ORGANIZE_GRANULARITIES:
        raise ValueError("整理粒度无效")
    device = base_dir.stat().st_dev
    preview = []
    planned = skipped = conflicts = 0
    destinations = set()
    for source in iter_videos(base_dir, extensions):
        if protection_reasons_for(source, protected_keywords or []):
            skipped += 1
            continue
        target = destination_folder_for(base_dir, infer_date_from_path(source), granularity)
        if source.parent == target:
            skipped += 1
            continue
        destination = target / source.name
        key = str(destination).casefold()
        # Inspect parents from the base down, without following a target symlink.
        parts = target.relative_to(base_dir).parts
        parents = [base_dir.joinpath(*parts[:i]) for i in range(1, len(parts) + 1)]
        unsafe_target = any(
            p.is_symlink() or (p.exists() and (not p.is_dir() or p.stat().st_dev != device))
            for p in parents
        )
        if unsafe_target or destination.is_symlink() or destination.exists() or key in destinations:
            conflicts += 1
            continue
        destinations.add(key)
        planned += 1
        if len(preview) < 30:
            preview.append({"from": str(source), "to": str(destination)})
    return {
        "dry_run": True, "executable": False, "guide": BATCH_GUIDE,
        "moved_count": 0, "planned_count": planned, "preview": preview,
        "skipped_count": skipped, "conflict_count": conflicts,
    }


def delete_selected(base_dir: Path, paths: list[str], mode: str) -> dict:
    """Legacy endpoint counts submissions only. Never dereference untrusted paths."""
    return {
        "dry_run": True, "executable": False, "guide": BATCH_GUIDE,
        "deleted_count": 0, "deleted": [], "skipped_count": len(paths),
        "reason": "Web 仅支持查询。文件操作需另行冻结并授权批次。",
    }


class AppHandler(BaseHTTPRequestHandler):
    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        host = self.headers.get("Host")
        port = self.server.server_port
        origin = self.headers.get("Origin")
        if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                or (origin and origin != f"http://{host}")
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        return True

    def end_headers(self):
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
            return
        if parsed.path == "/api/health":
            json_response(self, {"ok": True})
            return
        if parsed.path == "/api/media":
            params = parse_qs(parsed.query)
            try:
                file_path, snapshot = _scanned_video((params.get("media_id") or [""])[0])
                self.serve_media(file_path, snapshot)
            except (OSError, ValueError) as exc:
                json_response(self, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            return
        self.serve_static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8 * 1024 * 1024:
                raise ValueError("invalid request size")
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            json_response(self, {"error": "请求数据不是合法 JSON"}, HTTPStatus.BAD_REQUEST)
            return

        try:
            if not isinstance(payload, dict):
                raise ValueError("请求数据必须为对象")
            if parsed.path in {"/api/organize", "/api/delete"}:
                if payload.get("dry_run", True) is not True or payload.get("execute"):
                    raise ValueError(f"Web 仅支持预演。请参阅 {BATCH_GUIDE}")
            if parsed.path == "/api/analyze":
                base_dir, options = parse_analyze_payload(payload)
                json_response(
                    self,
                    analyze_folder_with_options(base_dir, options),
                )
                return

            if parsed.path == "/api/analyze/start":
                base_dir, options = parse_analyze_payload(payload)
                json_response(
                    self,
                    start_analyze_job(
                        base_dir,
                        options.threshold_mb,
                        use_size_filter=options.use_size_filter,
                        use_static_filter=options.use_static_filter,
                        static_threshold=options.static_threshold,
                        options=options,
                    ),
                    HTTPStatus.ACCEPTED,
                )
                return

            if parsed.path == "/api/analyze/status":
                job_id = payload.get("job_id", "")
                if not isinstance(job_id, str) or not job_id:
                    raise ValueError("分析任务 ID 无效")
                json_response(self, get_analyze_job(job_id))
                return

            if parsed.path == "/api/analyze/control":
                job_id = payload.get("job_id", "")
                action = payload.get("action", "")
                if not isinstance(job_id, str) or not job_id:
                    raise ValueError("分析任务 ID 无效")
                if not isinstance(action, str):
                    raise ValueError("分析控制命令无效")
                json_response(self, control_analyze_job(job_id, action))
                return

            if parsed.path == "/api/pick-folder":
                json_response(self, choose_folder())
                return

            if parsed.path == "/api/open-folder":
                json_response(self, open_folder(payload.get("folder", "")))
                return

            if parsed.path == "/api/reveal-file":
                json_response(self, reveal_file(payload.get("media_id", "")))
                return

            if parsed.path == "/api/open-file":
                json_response(self, open_video_file(payload.get("media_id", "")))
                return

            if parsed.path == "/api/organize":
                base_dir = sanitize_folder(payload.get("folder", ""))
                granularity = str(payload.get("organize_granularity", "day"))
                extensions = normalize_extensions(payload.get("extensions"))
                keywords = normalize_keywords(payload.get("protected_keywords"))
                json_response(self, organize_folder(base_dir, granularity, extensions, keywords))
                return

            if parsed.path == "/api/delete":
                base_dir = sanitize_folder(payload.get("folder", ""))
                paths = payload.get("paths", [])
                mode = payload.get("mode", "recycle")
                if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
                    raise ValueError("删除列表格式不正确")
                if mode not in {"recycle", "delete"}:
                    raise ValueError("删除模式无效")
                json_response(self, delete_selected(base_dir, paths, mode))
                return
        except (TypeError, ValueError, OverflowError) as exc:
            json_response(self, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        except Exception as exc:  # pragma: no cover
            json_response(self, {"error": f"处理失败: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        json_response(self, {"error": "未找到接口"}, HTTPStatus.NOT_FOUND)

    def serve_media(self, file_path: Path, snapshot: tuple[int, ...]) -> None:
        fd = os.open(file_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or _snapshot(info) != snapshot:
                raise ValueError("视频已变化，请重新分析")
            self._stream_media(stream, file_path, info.st_size)

    def _stream_media(self, stream, file_path: Path, file_size: int) -> None:
        mime_type, _ = mimetypes.guess_type(str(file_path))
        content_type = mime_type or "application/octet-stream"
        range_header = self.headers.get("Range")
        start = 0
        end = file_size - 1
        status = HTTPStatus.OK
        if range_header and range_header.startswith("bytes=") and file_size > 0:
            range_spec = range_header[6:].split(",", 1)[0].strip()
            if "-" in range_spec:
                start_str, end_str = range_spec.split("-", 1)
                try:
                    if start_str == "":
                        suffix_len = int(end_str)
                        start = max(0, file_size - suffix_len)
                    else:
                        start = int(start_str)
                        if end_str:
                            end = min(file_size - 1, int(end_str))
                except ValueError:
                    start, end = 0, file_size - 1
                if start < 0 or start >= file_size or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return
                status = HTTPStatus.PARTIAL_CONTENT

        length = max(0, end - start + 1) if file_size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()
        if length == 0:
            return
        try:
            stream.seek(start)
            remaining = length
            while remaining > 0:
                chunk = stream.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return

    def serve_static(self, raw_path: str) -> None:
        path = raw_path or "/"
        if path == "/":
            path = "/index.html"
        safe_path = path.lstrip("/")
        file_path = (STATIC_DIR / safe_path).resolve()
        if STATIC_DIR.resolve() not in file_path.parents and file_path != STATIC_DIR.resolve():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not file_path.exists() or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        mime_type, _ = mimetypes.guess_type(str(file_path))
        content = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args) -> None:
        # Query strings may contain private paths or media references.
        return


def create_server(port: int, max_attempts: int = 20) -> ThreadingHTTPServer:
    last_error = None
    for candidate_port in range(port, port + max_attempts):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate_port), AppHandler)
            if candidate_port != port:
                print(f"Port {port} is busy; using {candidate_port} instead.")
            return server
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            last_error = exc
    raise OSError(errno.EADDRINUSE, f"No available port from {port} to {port + max_attempts - 1}") from last_error


def main() -> None:
    port = int(os.environ.get("PORT", "8765"))
    server = create_server(port)
    actual_port = server.server_address[1]
    print(f"NAS Video Cleanup UI running at http://127.0.0.1:{actual_port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
