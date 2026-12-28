"""Offline DSM worker. Only the private state volume is writable."""

import argparse
import base64
import csv
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import stat
import sys
import tempfile
import time
from contextlib import closing, contextmanager, suppress
from itertools import islice
from pathlib import Path

import cv2
import numpy as np

from .adaptive import BASE, EXTRA, needs_second_look
from .highlights import signals
from .review_panel import card, panel
from .sources import csv_text, discover, root_device, stamp, verify

MODEL_SHA = "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f"


def detector():
    from vision.mp_persondet import MPPersonDet

    model = Path("/app/person.onnx")
    if hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA:
        raise ValueError("unexpected model")
    cv2.setNumThreads(1)
    net = MPPersonDet(str(model), scoreThreshold=0.35)
    net.infer(np.zeros((360, 640, 3), np.uint8))
    return net


REVISION = "person-v1"
SOURCE = Path("/input")
STATE = Path("/state")
LABELS = ("未检出人物", "疑似人物", "多人同框", "人物靠近", "身高差线索", "异常保护")


def check_state(state):
    """A private bind mount can still contain links to files outside the task."""
    if state.is_symlink() or not state.is_dir():
        raise ValueError("invalid state directory")
    device = state.stat().st_dev
    for name in (
        "lock",
        "PAUSE",
        "analysis.sqlite",
        "analysis.sqlite-journal",
        "analysis.sqlite-wal",
        "analysis.sqlite-shm",
        "progress.tmp",
        "progress.json",
        "review.tmp",
        "review.csv",
        "index.tmp",
        "index.html",
    ):
        try:
            info = (state / name).lstat()
        except FileNotFoundError:
            continue
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_dev != device
        ):
            raise ValueError("unsafe state file")


@contextmanager
def output(path, encoding="utf-8"):
    # Never truncate a previous report or follow a pre-existing temporary link.
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding=encoding, newline="", delete=False
    ) as stream:
        yield stream
    os.replace(stream.name, path)


def evidence(net, image):
    # MP virtual keypoints: centre of hips and a point defining the full body circle.
    h, w = image.shape[:2]
    people = []
    for row in net.infer(image):
        if not np.isfinite(row).all():
            raise ValueError("invalid landmarks")
        x, y, px, py = row[4:8]
        radius = float(np.hypot(px - x, py - y))
        if radius <= 0:
            raise ValueError("invalid radius")
        people.append(
            [
                float((x - radius * 0.35) / w),
                float((y - radius) / h),
                radius * 0.7 / w,
                2 * radius / h,
                float(row[-1]),
            ]
        )
    return {"people": people, "poses": [], "faces": []}


def priority(frame):
    hints = signals(frame)
    if hints["small"]:
        return 4
    if hints["near"]:
        return 3
    if hints["multi"]:
        return 2
    return int(bool(frame["people"]))


def analyze(path, net):
    import av

    try:
        return decode(path, net, av)
    except av.error.FFmpegError as exc:
        # Some PyAV exceptions inherit directly from Exception.
        raise ValueError("decode failed") from exc


def decode(path, net, av):
    samples = {}
    with (
        path.open("rb") as stream,
        av.open(
            stream, options={"protocol_whitelist": "pipe", "enable_drefs": "0"}
        ) as video,
    ):
        track = video.streams.video[0]
        track.codec_context.thread_count = 1
        if track.codec_context.width * track.codec_context.height > 4096 * 2304:
            raise ValueError("oversized")
        unit = float(track.time_base)
        duration = (
            track.duration * unit
            if track.duration
            else (video.duration or 0) / av.time_base
        )
        if not 0 < duration <= 3600:
            raise ValueError("duration")
        offset = track.start_time or 0

        def read(ratio):
            target = ratio * duration
            video.seek(offset + int(target / unit), stream=track, backward=True)
            for frame in video.decode(track):
                if frame.pts is None or frame.is_corrupt:
                    raise ValueError("frame")
                t = (frame.pts - offset) * unit
                # Prefer the preceding sync frame. Decode ahead for sparse GOPs.
                if t < target - min(2, duration * 0.08):
                    continue
                if t < 0 or abs(t - target) > max(0.25, duration * 0.12):
                    raise ValueError("timestamp")
                if frame.pts not in samples:
                    img = frame.reformat(
                        width=640, height=360, format="bgr24"
                    ).to_ndarray()
                    samples[frame.pts] = (round(t, 3), evidence(net, img), img)
                return samples[frame.pts][1]
            raise ValueError("short decode")

        first = [read(x) for x in BASE]
        if duration >= 1 and len(samples) != 3:
            raise ValueError("duplicate samples")
        if needs_second_look(first):
            for x in EXTRA:
                read(x)
    t, best, image = max(
        samples.values(), key=lambda s: (priority(s[1]), len(s[1]["people"]))
    )
    grid = cv2.resize(
        cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (16, 9), interpolation=cv2.INTER_AREA
    )
    ok, preview = cv2.imencode(
        ".jpg", cv2.resize(image, (320, 180)), [cv2.IMWRITE_JPEG_QUALITY, 70]
    )
    if not ok:
        raise ValueError("jpeg")
    detail = [
        (at, len(fr["people"]), priority(fr), [round(b[-1], 3) for b in fr["people"]])
        for at, fr, _ in sorted(samples.values())
    ]
    return (
        duration,
        priority(best),
        t,
        json.dumps(detail),
        grid.tobytes(),
        preview.tobytes(),
    )


def database(db, root):
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS config(source TEXT);
    CREATE TABLE IF NOT EXISTS clips(
      path TEXT PRIMARY KEY, sig TEXT, size INTEGER, start REAL, alarm INTEGER,
      duration REAL, level INTEGER, focus REAL, frames TEXT, grid BLOB,
      error TEXT, elapsed REAL, preview BLOB, generation INTEGER);
    CREATE INDEX IF NOT EXISTS ordering ON clips(start,path);
    """)
    info = root.stat()
    identity = f"{info.st_dev}:{info.st_ino}:{REVISION}:{MODEL_SHA}"
    row = db.execute("SELECT source FROM config").fetchone()
    if row and row[0] != identity:
        raise ValueError("source/model changed; use fresh private state")
    if not row:
        db.execute("INSERT INTO config VALUES(?)", (identity,))
    db.commit()


def grouped(rows):
    event = 0
    end = None
    prior = None
    for row in rows:
        t = row["start"]
        valid = t is not None and row["duration"] > 0 and row["level"] != 5
        if not valid or end is None or t > end:
            event += 1
            prior = None
            end = None
        similar = False
        if prior is not None and t - prior["start"] <= 600:
            similar = (
                cv2.norm(
                    np.frombuffer(row["grid"], np.uint8),
                    np.frombuffer(prior["grid"], np.uint8),
                    cv2.NORM_L1,
                )
                < 6 * 144
            )
        yield row, event, similar
        if valid:
            end = max(t + row["duration"], end or 0)
            prior = row


def review_tier(level, frames):
    """Sort uncertain detections separately without dropping the original hints."""
    if level == 5:
        return "异常保护"
    if not level:
        return "未检出抽查"
    values = [max(f[3], default=0) for f in frames]
    if (
        level == 4
        or any(v >= 0.60 for v in values)
        or sum(v >= 0.50 for v in values) >= 2
    ):
        return "优先复核"
    return "弱线索复核"


def report(db, state, generation, status, stats, preview):
    # Export only this scan, never stale records for vanished files.
    query = "SELECT * FROM clips WHERE generation=? ORDER BY start,path"
    counts = [0] * 6
    total = 0
    cards = []
    tiers = {}
    shown = [0] * 6
    with output(state / "review.csv", "utf-8-sig") as fp:
        out = csv.writer(fp)
        out.writerow(
            [
                "相对路径",
                "日期",
                "字节",
                "秒数",
                "连续组",
                "与前条相似",
                "复核顺序",
                "线索",
                "额外保护",
                "预览秒",
                "采样[秒,候选数,等级,置信度]",
                "异常",
            ]
        )
        for row, event, similar in grouped(db.execute(query, (generation,))):
            level = row["level"]
            counts[level] += 1
            tier = review_tier(level, json.loads(row["frames"]))
            tiers[tier] = tiers.get(tier, 0) + 1
            total += row["size"]
            name = csv_text(row["path"])
            guard = "关键词或时间不明" if row["alarm"] or row["start"] is None else ""
            out.writerow(
                [
                    name,
                    stamp(row["start"]),
                    row["size"],
                    row["duration"],
                    event,
                    int(similar),
                    tier,
                    LABELS[level],
                    guard,
                    row["focus"],
                    row["frames"],
                    row["error"],
                ]
            )
            if preview and row["preview"] and shown[level] < 12:
                shown[level] += 1
                data = base64.b64encode(row["preview"]).decode()
                cards.append(
                    (
                        (tier == "优先复核", level),
                        card(
                            row["path"],
                            tier,
                            "data:image/jpeg;base64," + data,
                            f"{LABELS[level]} · 组 {event} · {row['focus']} 秒 · {name}",
                        ),
                    )
                )
    summary = "".join(
        f"<span>{label} <b>{n}</b></span>" for label, n in zip(LABELS, counts)
    )
    breakdown = "　".join(f"{k} {v}" for k, v in tiers.items())
    summary += f"""<p>{status} · {sum(counts)} 条 · {total / 1e9:.3f} GB · {stats}</p><p>{breakdown}</p>
    每类线索按扫描顺序最多留 12 张。几何关系仅供参考，无法确定年龄。<a href="review.csv">完整复核表</a>"""
    page = panel("NAS 录像复核", summary, [c for _, c in sorted(cards, reverse=True)])
    with output(state / "index.html") as stream:
        stream.write(page)
    print(status, counts, stats)


def run(db, root, state, net, limit, minimum, stop, preview=True):
    check_state(state)
    database(db, root)
    device = root_device(root)
    begin = time.monotonic()
    cpu = time.process_time()
    generation = time.time_ns()
    done = cached = failures = 0
    nphotos = [0] * 6
    elapsed_sum = 0
    status = "限量预演" if limit else "扫描完成"

    def stats():
        import resource

        dt = max(0.001, time.monotonic() - begin)
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            rss /= 1024
        return (
            f"新处理 {done} · 复用 {cached} · 墙钟 {dt:.1f}s · 分析累计 {elapsed_sum:.1f}s · "
            f"本轮 {done * 3600 / dt:.0f} 条/小时 · CPU {(time.process_time() - cpu) * 100 / dt:.0f}% · 峰值 {rss / 1024:.0f} MiB"
        )

    def progress(phase):
        payload = {
            "status": phase,
            "processed": done,
            "cached": cached,
            "metrics": stats(),
            "updated": time.time(),
        }
        with output(state / "progress.json") as stream:
            json.dump(payload, stream, ensure_ascii=False)

    progress("扫描中")
    last = begin
    for path, sig, size, _, start, alarm in islice(
        discover(root, device), limit or None
    ):
        if stop() or (state / "PAUSE").exists():
            status = "已暂停"
            break
        if shutil.disk_usage(state).free < minimum:
            db.commit()
            progress("空间不足")
            return 3
        key = str(Path(path).relative_to(root))
        old = db.execute(
            "SELECT level,preview IS NOT NULL FROM clips WHERE path=? AND sig=? AND level<5",
            (key, sig),
        ).fetchone()
        if old:
            # Missing and replaced files must not consume this scan's preview quota.
            nphotos[old[0]] += old[1]
            db.execute(
                "UPDATE clips SET generation=?, alarm=?, start=? WHERE path=?",
                (generation, alarm, start, key),
            )
            cached += 1
            failures = 0

            if cached % 500 == 0:
                db.commit()
        else:
            tic = time.monotonic()
            row = {"path": path, "sig": sig}
            error = ""
            photo = None
            for attempt in range(2):
                try:
                    file = verify(root, device, row)
                    duration, level, focus, frames, grid, photo = analyze(file, net)
                    verify(root, device, row)
                    error = ""
                    break
                except (
                    OSError,
                    ValueError,
                    RuntimeError,
                    IndexError,
                    OverflowError,
                    cv2.error,
                ) as exc:
                    error = type(exc).__name__
                    if not attempt:
                        time.sleep(0.1)
            if error:
                duration, level, focus, frames, grid, photo = (
                    0,
                    5,
                    None,
                    "[]",
                    None,
                    None,
                )
            if not preview or nphotos[level] >= 12:
                photo = None
            nphotos[level] += int(photo is not None)
            elapsed = time.monotonic() - tic
            db.execute(
                "INSERT OR REPLACE INTO clips VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    sig,
                    size,
                    start,
                    alarm,
                    duration,
                    level,
                    focus,
                    frames,
                    grid,
                    error,
                    elapsed,
                    photo,
                    generation,
                ),
            )
            db.commit()
            elapsed_sum += elapsed
            done += 1
            failures = failures + 1 if error else 0
            if failures >= 6:
                status = "连续异常，已暂停"
                with suppress(FileExistsError):
                    (state / "PAUSE").touch(exist_ok=False)
                break
        if time.monotonic() - last > 15:
            progress("扫描中")
            last = time.monotonic()
    db.commit()
    report(db, state, generation, status, stats(), preview)
    progress(status)
    return 2 if failures >= 6 else 0


def bound(path):
    return any(
        line.split()[4] == str(path)
        for line in Path("/proc/self/mountinfo").read_text().splitlines()
    )


def main():
    import fcntl

    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=["check", "run"])
    cli.add_argument("--limit", type=int)
    cli.add_argument("--min-free-gib", type=int, default=100)
    cli.add_argument("--no-preview", action="store_true")
    args = cli.parse_args()
    if (args.limit is not None and args.limit < 1) or args.min_free_gib < 1:
        cli.error("invalid limit or disk reserve")
    import av

    net = detector()
    if args.action == "check":
        print("ONNX OK", av.__version__, cv2.__version__)
        return 0
    os.umask(0o077)
    if not (
        bound(SOURCE) and bound(STATE) and os.statvfs(SOURCE).f_flag & os.ST_RDONLY
    ):
        raise ValueError("require /input:ro and separate /state")
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    check_state(STATE)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (STATE / "PAUSE").exists():
            return 0
        if shutil.disk_usage(STATE).free < args.min_free_gib * 1024**3:
            print("空间不足")
            return 3
        with closing(sqlite3.connect(STATE / "analysis.sqlite")) as db:
            return run(
                db,
                SOURCE,
                STATE,
                net,
                args.limit,
                args.min_free_gib * 1024**3,
                lambda: stopping,
                not args.no_preview,
            )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - suppress private file names at CLI boundary
        print(
            "已停止",
            type(exc).__name__,
            "请检查只读挂载、工作区是否匹配、剩余空间及任务锁",
        )
        raise SystemExit(1)
