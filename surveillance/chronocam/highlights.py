"""Read-only family highlight proposals for a cached ChronoCam pilot."""

import argparse
import csv
import hashlib
import json
import math
import sqlite3
from contextlib import closing
from itertools import combinations
from pathlib import Path

import cv2
import numpy as np

from .sources import local, stamp
from .storage import artifact, atomic

TEMPLATE = Path(__file__).resolve().parents[2] / "app/chronocam/family.html"


def signals(frame):
    """Geometric review hints only. Never assign ages or relationships."""
    poses = [
        p for p in frame["poses"] if p[1][2] >= 0.25 and max(p[0][2], p[2][2]) >= 0.25
    ]
    faces = [f for f in frame["faces"] if f[4] >= 0.5]
    boxes = [b for b in frame["people"] if b[4] >= 0.4 and b[3] > 0.12]
    multi = max(len(poses), len(faces), len(boxes)) >= 2
    small = near = reach = proportion = False
    for a, b in combinations(boxes, 2):
        near |= abs(a[0] + a[2] / 2 - b[0] - b[2] / 2) < (a[2] + b[2]) * 0.85
        feet = abs(a[1] + a[3] - b[1] - b[3])
        if (
            feet < 0.09
            and min(a[3], b[3]) < 0.74 * max(a[3], b[3])
            and max(a[1] + a[3], b[1] + b[3]) < 0.98
        ):
            small = True
    for p in poses:
        nose, neck, hip = p[:3]
        if min(nose[2], hip[2]) > 0.35 and hip[1] - neck[1] > 0.08:
            for x, y, w, h, _ in faces:
                if (
                    x <= nose[0] <= x + w
                    and y <= nose[1] <= y + h
                    and h > 0.65 * (hip[1] - neck[1])
                ):
                    proportion = True
        left, right = p[7:9]
        span = abs(left[0] - right[0])
        if (
            min(nose[2], left[2], right[2]) > 0.45
            and span > 0.055
            and abs(left[1] - right[1]) < 0.06
        ):
            for x, y, w, h, _ in faces:
                if (
                    x <= nose[0] <= x + w
                    and y <= nose[1] <= y + h
                    and 0.61 * span < w < span
                ):
                    proportion = True
        for q in poses:
            if p is q:
                continue
            dist = math.dist(neck[:2], q[1][:2])
            if 0.035 < dist < 0.32:
                near = True
                reach |= any(
                    hand[2] > 0.35 and math.dist(hand[:2], pt[:2]) < 0.09
                    for hand in p[5:7]
                    for pt in q[:3]
                    if pt[2] > 0.3
                )
    return {
        "multi": multi,
        "near": near,
        "reach": reach,
        "small": small,
        "proportion": proportion,
    }


def rank(row, frames, duration, failed):
    failed = (
        failed
        or row["start"] is None
        or not duration
        or not math.isfinite(duration)
        or not frames
        or any(t < 0 or t >= duration for t in frames)
    )
    by_time = {t: signals(frame) for t, frame in frames.items()}
    weights = {"multi": 1, "near": 2, "reach": 4, "small": 15, "proportion": 14}
    points = {t: sum(weights[k] for k, v in f.items() if v) for t, f in by_time.items()}
    best = max(points, key=points.get, default=None)
    hits = {k: [t for t, d in by_time.items() if d[k]] for k in weights}
    reasons = [
        name
        for k, name in [
            ("small", "同景身高差"),
            ("proportion", "头身比例待核"),
            ("reach", "手部靠近他人"),
            ("near", "人物靠近"),
            ("multi", "多人同框"),
        ]
        if hits[k]
    ]
    if failed:
        reasons.insert(0, "异常保护")
    return {
        "id": row["id"],
        "room": row["room"],
        "date": stamp(row["start"])[:19].replace("T", " "),
        "start": row["start"],
        "size": row["size"],
        "uri": Path(row["path"]).as_uri(),
        "frames": sorted(frames),
        "hints": hits,
        "reason": " · ".join(reasons) or "其余样本，留意独处片段",
        "focus": best,
        "score": points.get(best, 0) + sum(min(3, v) * 0.3 for v in points.values()),
        "interval": [round(max(0, best - 6), 2), round(min(duration, best + 9), 2)]
        if not failed and points[best]
        else [],
        "failed": failed,
        "month": stamp(row["start"])[:7],
        "duplicate": None,
        "shortlist": False,
    }


def shortlist(rows, features, budget, fraction=0.1):
    chosen = []
    for r in sorted(rows, key=lambda x: (-x["score"], x["id"])):
        if r["failed"] or not r["interval"]:
            continue
        for other in chosen:
            if r["room"] != other["room"] or abs(r["start"] - other["start"]) > 600:
                continue
            if np.mean(np.abs(features[r["id"]] - features[other["id"]])) < 6:
                r["duplicate"] = other["id"]
                break
        else:
            chosen.append(r)
    # Prefer the strongest clip per month, then fill remaining review slots by score.
    first = {}
    for r in chosen:
        first.setdefault(r["month"], r)
    priority = [*first.values(), *[r for r in chosen if r is not first[r["month"]]]]
    remaining = sum(r["size"] for r in rows) * fraction
    for r in priority:
        if not budget:
            break
        if r["size"] <= remaining:
            r["shortlist"] = True
            budget -= 1
            remaining -= r["size"]
    return sorted(
        rows,
        key=lambda x: (
            not x["shortlist"],
            not x["failed"],
            bool(x["duplicate"]),
            -x["score"],
            x["id"],
        ),
    )


def build(work, budget):
    # The offline NAS package only uses signals(), without Apple Vision.
    from .pose_cache import digest

    work = local(work)
    if not 1 <= budget <= 20:
        raise ValueError("优先复核数量须在 1 到 20 之间")
    rows = []
    features = {}
    sample = json.loads(artifact(work / "sample.json").read_bytes())
    tool_sha = digest(work / "highlights/pose")
    for row in sample:
        n = row["id"]
        if type(n) != int or not 1 <= n <= 200 or n in features:
            raise ValueError("样本编号异常")
        if (
            row["room"] not in ("客厅", "卧室")
            or type(row["size"]) != int
            or row["size"] < 0
        ):
            raise ValueError("房间或录像大小异常")
        dbpath = artifact(work / str((n - 1) // 100) / "chronocam.sqlite")
        if any(
            artifact(Path(str(dbpath) + suffix)).exists()
            for suffix in ("-wal", "-journal")
        ):
            raise ValueError("请先关闭并完成快照检查点")
        with closing(
            sqlite3.connect(dbpath.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            record = db.execute(
                "select duration,state,path,sig,size,start from clips where id=?", (n,)
            ).fetchone()
        if not record or record[2:] != (
            row["path"],
            row["sig"],
            row["size"],
            row["start"],
        ):
            raise ValueError("样本快照不匹配")
        frames = {}
        tiles = []
        for t in json.loads(artifact(work / f"audit/{n}.json").read_text())["selected"]:
            if type(t) != int or t < 0 or t in frames:
                raise ValueError("时间点无效")
            frames[t] = json.loads(
                artifact(work / f"highlights/poses/{n}-{t}.json").read_text()
            )
            image = artifact(work / f"audit/{n}-{t}.jpg")
            if (
                frames[t].get("image_sha") != digest(image)
                or frames[t].get("tool_sha") != tool_sha
            ):
                raise ValueError("姿态缓存与抽帧或提取器不匹配，请重新运行 pose_cache")
            img = cv2.imread(str(image), 0)
            if img is None:
                raise ValueError("缺少抽帧")
            tiles.append(cv2.resize(img, (32, 18), interpolation=cv2.INTER_AREA))
        features[n] = np.mean(tiles, axis=0) if tiles else None
        rows.append(rank(row, frames, record[0], record[1] != "done"))
    rows = shortlist(rows, features, budget)
    identities = sorted((r["id"], r["path"], r["sig"]) for r in sample)
    batch = hashlib.sha256(json.dumps(identities).encode()).hexdigest()
    with atomic(work / "成长精选.html") as html:
        html.write(
            TEMPLATE.read_text(encoding="utf8")
            .replace("BATCH_ID", batch)
            .replace(
                "RECORDS", json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
            )
        )
    with atomic(work / "成长精选.csv") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "编号",
                "房间",
                "日期",
                "优先复核",
                "依据",
                "建议秒区间",
                "相似编号",
                "原片字节",
                "原片动作",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r[k]
                    for k in [
                        "id",
                        "room",
                        "date",
                        "shortlist",
                        "reason",
                        "interval",
                        "duplicate",
                        "size",
                    ]
                ]
                + ["原位保留"]
            )
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="从本地双房间试点缓存生成成长精选预演")
    cli.add_argument("work", type=Path)
    cli.add_argument("--limit", type=int, default=20)
    args = cli.parse_args()
    if not 1 <= args.limit <= 20:
        cli.error("limit 须在 1 到 20 之间")
    items = build(args.work, args.limit)
    print("总数", len(items), "优先复核", sum(r["shortlist"] for r in items))
