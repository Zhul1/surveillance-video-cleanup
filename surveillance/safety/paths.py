"""Trust only the system data volume for artifacts and known SMB rooms for sources."""
from contextlib import contextmanager
from pathlib import Path
import os
import stat
import subprocess
import sys
from urllib.parse import unquote

ROOMS = (Path("/Volumes/Videos/监控视频/客厅"), Path("/Volumes/TV_Shows/监控视频/卧室"))
SYSTEM = Path("/private") if sys.platform == "darwin" else Path("/")


def _absolute(path: Path) -> Path:
    path = Path(path).expanduser()
    if ".." in path.parts:
        raise ValueError("parent traversal is forbidden")
    path = path.absolute()
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",)):
        path = SYSTEM.joinpath(*path.parts[1:])
    return path


def _check_parts(path: Path, root: Path, device: int) -> None:
    current = root
    for part in path.relative_to(root).parts:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or info.st_dev != device:
            raise ValueError("symlink or unexpected mount in path")


def local_path(path: Path) -> Path:
    path = _absolute(path)
    if path.parts[1:2] == ("Volumes",) or any(path.is_relative_to(r) for r in ROOMS):
        raise ValueError("local output required")
    # On macOS /Users and /private live on the writable Data volume.
    device = SYSTEM.stat().st_dev
    _check_parts(path, Path("/"), device)
    return path


def local_file(path: Path) -> Path:
    path = local_path(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("expected a regular, unlinked local file")
    return path


def new_output_dir(path: Path) -> Path:
    path = local_path(path)
    with _directory(path.parent, create=True) as parent:
        os.mkdir(path.name, mode=0o700, dir_fd=parent)
    return local_path(path)


def output_file(path: Path, *, resume: bool = False) -> Path:
    path = local_path(path)
    if path.exists():
        if not resume:
            raise FileExistsError(path)
        return local_file(path)
    with _directory(path.parent, create=True):
        pass
    return local_path(path)


def mount_identity(root: Path) -> str:
    """Return the actual server/share, excluding login information."""
    mount = root.parents[1]
    if not mount.is_mount() or mount.is_symlink():
        raise ValueError("expected NAS mount missing")
    table = subprocess.check_output(["/sbin/mount", "-t", "smbfs"], text=True, timeout=10)
    for line in table.splitlines():
        remote, sep, flags = line.partition(f" on {mount} (")
        if sep and flags.startswith("smbfs,") and remote.startswith("//"):
            identity = remote[2:].rsplit("@", 1)[-1]
            host, _, share = identity.partition("/")
            if host and unquote(share).casefold() == mount.name.casefold():
                return identity
    raise ValueError("unexpected SMB mount or share")


def source_root(path: Path) -> Path:
    path = _absolute(path)
    root = next((r for r in ROOMS if path.is_relative_to(r)), None)
    if root is None or any(p.casefold() in {"#recycle", "@eadir"} for p in path.parts):
        raise ValueError("outside authorized camera directories")
    mount_identity(root)
    mount = root.parents[1]
    _check_parts(path, mount, mount.stat().st_dev)
    if not root.is_dir():
        raise ValueError("camera root unavailable")
    return root


def source_file(path: Path) -> Path:
    path = _absolute(path)
    source_root(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("expected regular single-link source")
    return path


@contextmanager
def _directory(path: Path, *, create=False):
    """Pin each component before creating or opening its child."""
    device = SYSTEM.stat().st_dev
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open("/", flags)
    try:
        for name in path.parts[1:]:
            try:
                child = os.open(name, flags, dir_fd=parent)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(name, mode=0o700, dir_fd=parent)
                except FileExistsError:
                    pass
                child = os.open(name, flags, dir_fd=parent)
            os.close(parent)
            parent = child
            if os.fstat(parent).st_dev != device:
                raise ValueError("nonlocal artifact parent")
        yield parent
    finally:
        os.close(parent)


def _open_artifact(path: Path, *, append=False):
    path = local_path(path)
    device = SYSTEM.stat().st_dev
    with _directory(path.parent) as parent:
        mode = os.O_APPEND if append else os.O_CREAT | os.O_EXCL
        fd = os.open(path.name, os.O_WRONLY | mode | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=parent)
    info = os.fstat(fd)
    if info.st_dev != device or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise ValueError("unsafe output target")
    return fd


def open_binary_output(path: Path):
    return os.fdopen(_open_artifact(path), "wb")


def open_output(path: Path, *, append=False):
    return os.fdopen(_open_artifact(path, append=append), "a" if append else "w",
                     encoding="utf-8", newline="")


def write_text(path: Path, content: str) -> None:
    with open_output(path) as stream:
        stream.write(content)


def write_jpeg(path: Path, image, quality: int) -> None:
    import cv2
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    with open_binary_output(path) as stream:
        stream.write(encoded.tobytes())


def video_input(path: Path) -> Path:
    """Allow private local fixtures or an authorized SMB source."""
    path = _absolute(path)
    if any(p.casefold() in {"#recycle", "@eadir"} for p in path.parts):
        raise ValueError("metadata or recycle directory")
    if path.parts[1:2] == ("Volumes",):
        return source_file(path)
    return local_file(path)
