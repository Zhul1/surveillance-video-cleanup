"""Read-only discovery for an explicitly selected camera tree."""

import os
import re
import stat
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from surveillance.safety.paths import local_path
from surveillance.safety.policy import PROTECTED_KEYWORDS

ZONE = timezone(timedelta(hours=8))
SKIP = {"#recycle", "@eadir", ".nas-video-cleanup-trash", "$recycle.bin", ".trashes"}
VIDEO = {
    ".mp4",
    ".mov",
    ".m4v",
    ".mkv",
    ".avi",
    ".ts",
    ".mts",
    ".h264",
    ".264",
    ".h265",
    ".265",
    ".hevc",
}
DAY = r"20\d\d[-_]?\d\d[-_]?\d\d"
CLOCK = r"\d\d[-_:]?\d\d[-_:]?\d\d"


def csv_text(value):
    """Keep camera names and relative paths literal in spreadsheet readers."""
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def metadata(root, path):
    """Parse calendar names, date/hour folders, or Unix seconds/milliseconds."""
    dirs = list(path.relative_to(root).parts[:-1])
    parents = [root.name, *dirs]
    stem = re.sub(r"(\d\d)[Mm](\d\d)[Ss]", r"\1_\2", path.stem)
    camera = root.name
    camera_dirs = []
    for part in dirs:
        # 01/ and 02/ often name different cameras. An hour is only
        # meaningful after a date, where the camera prefix already ends.
        if re.fullmatch(
            DAY + r"(?:[-_ ]?\d{2})?|20\d\d(?:[-_]?(?:0[1-9]|1[012]))?", part
        ) or (
            not camera_dirs
            and re.fullmatch(DAY, root.name)
            and re.fullmatch(r"\d\d", part)
        ):
            break
        camera_dirs.append(part)
        camera = "/".join(camera_dirs)
    if re.fullmatch(DAY + r"(?:\d{2})?", camera) and not dirs:
        camera = root.parent.name or camera
    match = re.search(rf"(?<!\d)({DAY})[ T_-]?({CLOCK})(?!\d)", stem)
    if match:
        value = "".join(match.groups())
    else:
        epoch = re.search(r"(?<!\d)(\d{13}|\d{10})(?!\d)", stem)
        if epoch:
            seconds = int(epoch[1]) / (1000 if len(epoch[1]) == 13 else 1)
            if 946684800 <= seconds < 4102444800:
                return camera, seconds
        day = re.fullmatch(rf"({DAY})(?:[-_ ]?(\d\d))?", parents[-1])
        clock = re.match(rf"({CLOCK})(?!\d)", stem)
        minute = re.match(r"(\d\d)[_-]?(\d\d)(?!\d)", stem)
        if day and clock:
            value = day[1] + clock[1]
        elif day and day[2] and minute:
            value = day[1] + day[2] + "".join(minute.groups())
        elif (
            len(parents) >= 2
            and re.fullmatch(DAY, parents[-2])
            and re.fullmatch(r"\d\d", parents[-1])
            and minute
        ):
            value = parents[-2] + parents[-1] + "".join(minute.groups())
        else:
            return camera, None
    try:
        return camera, datetime.strptime(
            re.sub(r"\D", "", value), "%Y%m%d%H%M%S"
        ).replace(tzinfo=ZONE).timestamp()
    except ValueError:
        return camera, None


def stamp(t):
    return (
        datetime.fromtimestamp(t, ZONE).isoformat(timespec="milliseconds")
        if t is not None
        else ""
    )


def absolute(path):
    path = Path(path).expanduser().absolute()
    if ".." in path.parts:
        raise ValueError("请使用不含 .. 的路径")
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",)):
        path = Path("/private", *path.parts[1:])
    return path


def linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024


def check_components(path, source=False):
    for part in [*reversed(path.parents), path]:
        if source and part.name.casefold() in SKIP:
            raise ValueError("禁止使用回收站或元数据目录")
        try:
            if linked(part.lstat()):
                raise ValueError("请勿使用链接或重解析点")
        except FileNotFoundError:
            if source:
                raise
            break


def local(path):
    path = absolute(path)
    if os.name != "nt":
        return local_path(path)
    import ctypes

    if (
        path.drive.startswith("\\\\")
        or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3
    ):
        raise ValueError("请使用本机固定磁盘")
    check_components(path)
    return path


def root_device(root):
    check_components(root, True)
    if not root.is_dir():
        raise ValueError("录像根目录不可用")
    if sys.platform == "darwin" and root.parts[1:2] == ("Volumes",):
        if len(root.parts) < 3 or not Path(*root.parts[:3]).is_mount():
            raise ValueError("外部卷尚未挂载")
    return root.stat().st_dev


def check_separate(root, work, *, offline=False):
    """Reject nesting, including aliases on case-insensitive local disks."""

    def key(path):
        if sys.platform == "darwin":
            return Path(unicodedata.normalize("NFC", str(path)).casefold())
        return path

    src, dst = key(root), key(work)
    if dst.is_relative_to(src) or src.is_relative_to(dst):
        raise ValueError("工作目录和原片目录必须分开")
    if offline:
        return
    if root.exists() and any(
        p.exists() and p.samefile(root) for p in (work, *work.parents)
    ):
        raise ValueError("工作目录位于原片内")
    if work.exists() and any(p.exists() and p.samefile(work) for p in root.parents):
        raise ValueError("原片位于工作目录内")


def signature(info):
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def verify(root, device, row):
    path = Path(row["path"])
    if (
        ".." in path.parts
        or not path.is_relative_to(root)
        or path.suffix.lower() not in VIDEO
    ):
        raise ValueError("超出任务范围")
    check_components(path, True)
    info = path.stat()
    if (
        info.st_dev != device
        or not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or signature(info) != row["sig"]
    ):
        raise ValueError("挂载或源片已变化")
    return path


def discover(root, device):
    def fail(exc):
        raise exc

    for folder, dirs, names in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = [
            name
            for name in sorted(dirs)
            if name.casefold() not in SKIP
            and not linked(info := (base / name).lstat())
            and info.st_dev == device
        ]
        for name in sorted(names):
            path = base / name
            if path.suffix.lower() not in VIDEO or name.startswith("._"):
                continue
            info = path.lstat()
            if (
                linked(info)
                or info.st_dev != device
                or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
            ):
                continue
            camera, start = metadata(root, path)
            name_in_scope = str(Path(root.name) / path.relative_to(root)).casefold()
            alarm = any(k in name_in_scope for k in PROTECTED_KEYWORDS)
            yield str(path), signature(info), info.st_size, camera, start, alarm
