"""Incremental discovery, bounded process pool and resumable checkpoints."""

import csv
import json
import multiprocessing
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import media
from .metrics import Monitor
from .sources import (
    ZONE,
    check_separate,
    csv_text,
    discover,
    local,
    root_device,
    stamp,
    verify,
)
from .storage import atomic, connect, exclusive, get, parts_for, plan, put


def inventory(db, root, device, fresh):
    db.execute("UPDATE clips SET seen=0,grp=NULL,elapsed=0")
    db.execute("DELETE FROM parts")
    if fresh:
        db.execute("UPDATE clips SET state='pending'")
    db.commit()
    size = count = 0
    last = time.monotonic()
    for record in discover(root, device):
        path, sig, length, _camera, _start, _alarm = record
        # A replacement must never inherit the previous file's review or result.
        db.execute("DELETE FROM clips WHERE path=? AND sig<>?", (path, sig))
        db.execute(
            """INSERT INTO clips(path,sig,size,camera,start,alarm) VALUES (?,?,?,?,?,?)
            ON CONFLICT(path) DO UPDATE SET seen=1, camera=excluded.camera,
                start=excluded.start, alarm=excluded.alarm""",
            record,
        )
        count += 1
        size += length
        if count % 256 == 0 or time.monotonic() - last > 1:
            last = time.monotonic()
            put(db, "status", {"phase": "扫描中", "total": count, "size": size})
            db.commit()
            if get(db, "pause"):
                break
    db.execute("""UPDATE clips SET state='pending',result='{}',duration=0,error='',elapsed=0
                  WHERE seen=1 AND state!='done'""")
    db.commit()
    return count, size


def process(db, root, device, cfg, workers, retries, status):
    pending = db.execute(
        "SELECT count(*) FROM clips WHERE seen=1 AND state='pending'"
    ).fetchone()[0]
    cached = status["total"] - pending
    meter = Monitor()
    meter.thread.start()
    status.update(phase="检测中", done=cached, cached=cached, failed=0)
    put(db, "status", status)
    db.commit()
    inflight = {}
    cursor = 0
    last = printed = 0
    try:
        with ProcessPoolExecutor(
            workers, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            while True:
                if not get(db, "pause"):
                    rows = db.execute(
                        """SELECT id,path,sig FROM clips
                        WHERE seen=1 AND state='pending' AND id>? ORDER BY id LIMIT ?""",
                        (cursor, 2 * workers - len(inflight)),
                    ).fetchall()
                    for row in rows:
                        cursor = row["id"]
                        job = pool.submit(
                            media.worker, root, device, dict(row), cfg, retries
                        )
                        inflight[job] = cursor
                if not inflight:
                    break
                finished, _ = wait(inflight, timeout=0.5, return_when=FIRST_COMPLETED)
                for job in finished:
                    result, error, attempts, elapsed = job.result()
                    duration = result.get("duration", 0)
                    db.execute(
                        """UPDATE clips SET state=?,result=?,error=?,attempts=attempts+?,
                        elapsed=?,duration=? WHERE id=?""",
                        (
                            "failed" if error else "done",
                            json.dumps(result, ensure_ascii=False),
                            error,
                            attempts,
                            elapsed,
                            duration,
                            inflight.pop(job),
                        ),
                    )
                    meter.count += 1
                    meter.seconds += duration
                    meter.cumulative += elapsed
                    status["failed" if error else "done"] += 1
                if time.monotonic() - last >= 0.5 or finished:
                    status["metrics"] = meter.report(pending - meter.count, workers)
                    put(db, "status", status)
                    db.commit()
                    if time.monotonic() - printed > 5:
                        printed = time.monotonic()
                        print(
                            f"检测 {cached + meter.count}/{status['total']} · 异常 {status['failed']}",
                            flush=True,
                        )
                    last = time.monotonic()
    finally:
        status["metrics"] = meter.report(pending - meter.count, workers)
        meter.stop.set()
        meter.thread.join()


def reasons(row, data, now, parts=()):
    tags = list(data.get("labels", []))
    if row["state"] == "pending":
        return ["等待检测"]
    if parts and not data.get("hits"):
        tags.append("事件边界或缓冲")
    if row["alarm"]:
        tags.append("保护关键词")
    if row["start"] is None:
        tags.append("时间未知")
    elif row["start"] + row["duration"] >= now - 30 * 86400:
        tags.append("近期保护")
    if row["error"]:
        tags.append("分析异常")
    if not data.get("known"):
        tags.append("时长未核实")
    if row["review"] == "keep":
        tags.append("人工保留")
    return tags or ["静止待复核"]


def reports(db, work, status):
    now = time.time()
    with atomic(work / "manifest.csv") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "编号",
                "摄像头",
                "开始时间",
                "原路径",
                "源快照",
                "字节",
                "秒",
                "状态",
                "保护与信号",
                "检测详情",
                "事件区间",
                "人工复核",
                "异常",
                "累计尝试次数",
                "本次检测秒",
                "源文件动作",
            ]
        )
        for row in db.execute(
            "SELECT * FROM clips WHERE seen=1 ORDER BY camera,start,id"
        ):
            data = json.loads(row["result"])
            data.pop("first", None)
            data.pop("last", None)
            parts = parts_for(db, row["id"])
            tags = reasons(row, data, now, parts)
            writer.writerow(
                [
                    row["id"],
                    csv_text(row["camera"]),
                    stamp(row["start"]),
                    row["path"],
                    row["sig"],
                    row["size"],
                    row["duration"],
                    row["state"],
                    "、".join(tags),
                    json.dumps(data, ensure_ascii=False),
                    json.dumps(parts),
                    row["review"],
                    row["error"],
                    row["attempts"],
                    round(row["elapsed"], 3),
                    "原位保留",
                ]
            )
    with atomic(work / "report.json") as stream:
        json.dump(
            {"status": status, "config": get(db, "config"), "source_action": "none"},
            stream,
            ensure_ascii=False,
            indent=2,
        )


def run(work, config, workers=2, retries=1, fresh=False):
    work = local(work)
    root, device = Path(config["root"]), config["device"]
    check_separate(root, work)
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    create = not (work / "chronocam.sqlite").exists()
    if create and any(work.iterdir()):
        raise ValueError("请使用空的专用工作目录")
    with exclusive(work), closing(connect(work, create=create)) as db:
        if get(db, "config", config) != config:
            raise ValueError("目录、挂载、模型或检测配置已变化，请指定新的工作目录")
        put(db, "config", config)
        put(db, "pause", False)
        status = {"phase": "扫描中", "total": 0, "size": 0}
        put(db, "status", status)
        db.commit()
        try:
            if root_device(root) != device:
                raise ValueError("挂载已变化")
            count, size = inventory(db, root, device, fresh)
            status.update(total=count, size=size)
            if not get(db, "pause"):
                process(db, root, device, config, workers, retries, status)
            if get(db, "pause"):
                status["phase"] = "已暂停"
            else:
                if root_device(root) != device:
                    raise ValueError("挂载已变更")
                status["phase"] = "整理事件"
                put(db, "status", status)
                db.commit()
                status["events"] = plan(db, config)
                status["video_s"] = db.execute(
                    "SELECT coalesce(sum(duration),0) FROM clips WHERE seen=1"
                ).fetchone()[0]
                status["useful_s"] = round(
                    db.execute("SELECT coalesce(sum(b-a),0) FROM parts").fetchone()[0],
                    3,
                )
                status["phase"] = "完成" if not status["failed"] else "部分异常"
                reports(db, work, status)
        except BaseException:
            db.rollback()
            status["phase"] = "已中断"
            raise
        finally:
            put(db, "status", status)
            db.commit()
        return status


def export(work):
    with closing(connect(work)) as db, exclusive(work):
        config = get(db, "config")
        root = Path(config["root"])
        check_separate(root, local(work))
        if (
            get(db, "status")["phase"] not in ("完成", "部分异常")
            or root_device(root) != config["device"]
        ):
            raise ValueError("任务未完成或挂载已变更")
        batch = datetime.now(ZONE).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        target = local(work / "exports" / batch)
        target.mkdir(mode=0o700, parents=True)
        rows = db.execute("""SELECT c.*,p.event,p.a,p.b FROM clips c LEFT JOIN parts p
            ON c.id=p.clip AND c.review!='keep' WHERE c.seen=1 AND c.state='done'
            AND (c.review='keep' OR p.event IS NOT NULL) ORDER BY c.id,p.a""")
        count = 0
        with (target / "outputs.csv").open("x", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(
                [
                    "事件",
                    "摄像头",
                    "录像时间",
                    "原片",
                    "起点秒",
                    "终点秒",
                    "输出",
                    "实际秒",
                ]
            )
            for row in rows:
                path = verify(root, config["device"], row)
                event = row["event"] or -row["id"]
                a, b = (row["a"], row["b"]) if row["event"] else (0, row["duration"])
                suffix = path.suffix.lower()
                raw = json.loads(row["result"]).get("raw")
                if raw:
                    a, b = 0, row["duration"]
                ext = (
                    suffix
                    if raw
                    else ".mp4"
                    if suffix in {".mp4", ".m4v", ".mov"}
                    else ".mkv"
                )
                name = f"event-{event}_{row['id']}_{path.stem[:48]}{ext}"
                out = local(target / name)
                tmp = local(target / ("partial-" + name))
                actual = media.copy_clip(path, tmp, a, b, row["duration"])
                verify(root, config["device"], row)
                tmp.rename(out)
                writer.writerow(
                    [
                        event,
                        csv_text(row["camera"]),
                        stamp(row["start"]),
                        path,
                        a,
                        b,
                        out,
                        actual,
                    ]
                )
                file.flush()
                db.execute(
                    "INSERT INTO exports VALUES (?,?,?,?,?,?,?)",
                    (batch, event, row["id"], str(out), a, b, actual),
                )
                db.commit()
                count += 1
        return count
