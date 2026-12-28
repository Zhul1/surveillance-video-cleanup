"""A private local workspace holds one immutable scan configuration."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from .sources import check_separate, local

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clips(
 id INTEGER PRIMARY KEY AUTOINCREMENT,path TEXT NOT NULL UNIQUE,sig TEXT,size INTEGER,
 camera TEXT,start REAL,alarm INTEGER,seen INTEGER DEFAULT 1,
 state TEXT DEFAULT 'pending',result TEXT DEFAULT '{}',error TEXT DEFAULT '',
 attempts INTEGER DEFAULT 0,elapsed REAL DEFAULT 0,review TEXT DEFAULT '',
 duration REAL DEFAULT 0,grp INTEGER,offset REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS pending ON clips(seen,state,id);
CREATE INDEX IF NOT EXISTS chronological ON clips(seen,camera,start,id);
CREATE INDEX IF NOT EXISTS in_group ON clips(grp,offset);
CREATE TABLE IF NOT EXISTS parts(
 event INTEGER,clip INTEGER,a REAL,b REAL,PRIMARY KEY(event,clip));
CREATE INDEX IF NOT EXISTS by_clip ON parts(clip);
CREATE TABLE IF NOT EXISTS exports(
 batch TEXT,event INTEGER,clip INTEGER,path TEXT UNIQUE,a REAL,b REAL,actual REAL);
"""


def artifact(path):
    path = local(path)
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("输出文件不安全")
    return path


def database_path(work, name):
    path = artifact(work / name)
    for suffix in ("-journal", "-wal", "-shm"):
        artifact(Path(str(path) + suffix))
    return path


def connect(work, create=False):
    path = database_path(work, "chronocam.sqlite")
    if not create:
        if not path.is_file():
            raise ValueError("未找到 ChronoCam 任务库")
        # A normal connection creates WAL sidecars even for SELECT. Check
        # closed workspaces without writing, and consult an active WAL if present.
        mode = (
            "?mode=ro" if Path(str(path) + "-wal").exists() else "?mode=ro&immutable=1"
        )
        with closing(
            sqlite3.connect(path.as_uri() + mode, uri=True, timeout=15)
        ) as check:
            cfg = get(check, "config")
            if not cfg:
                raise ValueError("任务配置缺失")
            # Status polling must work even when the source is disconnected.
            check_separate(Path(cfg["root"]), path.parent, offline=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        if create:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def exclusive(work):
    # SQLite releases the process lock even on an abrupt exit.
    lock = sqlite3.connect(database_path(work, "writer.sqlite"), timeout=0)
    try:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            raise ValueError("此目录已有任务正在运行") from None
        yield
    finally:
        lock.close()


def get(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return default if row is None else json.loads(row[0])


def put(db, key, value):
    db.execute(
        "INSERT OR REPLACE INTO meta VALUES (?,?)",
        (key, json.dumps(value, ensure_ascii=False)),
    )


@contextmanager
def atomic(path):
    path = artifact(path)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as file:
        yield file
    os.replace(file.name, path)


def parts_for(db, clip):
    return [
        dict(p)
        for p in db.execute(
            "SELECT event,a,b FROM parts WHERE clip=? ORDER BY event", (clip,)
        )
    ]


def plan(db, cfg):
    """Assign exact contiguous runs, then project padded events back onto their files."""
    db.execute("DELETE FROM parts")
    group = offset = 0
    tail = None
    prior = None
    windows = db.execute("SELECT * FROM clips WHERE seen=1 ORDER BY camera,start,id")
    db.execute("CREATE TEMP TABLE IF NOT EXISTS windows(grp INTEGER,a REAL,b REAL)")
    db.execute("DELETE FROM windows")
    for row in windows:
        data = json.loads(row["result"])
        start = row["start"]
        reliable = start is not None and data.get("known")
        if not reliable or prior != (row["camera"], start):
            group = row["id"]
            offset = 0
        elif tail and data.get("first"):
            head = bytes.fromhex(data["first"])
            diff = sum(abs(x - y) >= cfg["delta"] for x, y in zip(tail, head))
            if diff >= cfg["area"] * len(head):
                db.execute(
                    "INSERT INTO windows VALUES (?,?,?)",
                    (
                        group,
                        offset - cfg["before"] - 1 / cfg["fps"],
                        offset + cfg["after"] + 1 / cfg["fps"],
                    ),
                )
        tail = bytes.fromhex(data.get("last", ""))
        db.execute(
            "UPDATE clips SET grp=?,offset=? WHERE id=?", (group, offset, row["id"])
        )
        duration = row["duration"]
        prior = (row["camera"], round(start + duration, 6)) if reliable else None
        hits = [(0, duration)] if row["alarm"] and duration else data.get("hits", [])
        if hits and data.get("raw"):
            hits = [(0, duration)]
        for a, b in hits:
            db.execute(
                "INSERT INTO windows VALUES (?,?,?)",
                (
                    group,
                    offset + a - cfg["before"],
                    offset + min(b, duration) + cfg["after"],
                ),
            )
        offset = round(offset + duration, 6)
    event = 0

    def project(group, a, b):
        nonlocal event
        event += 1
        # Start with the predecessor so long continuous runs do not cause quadratic scans.
        db.execute(
            """INSERT INTO parts
          SELECT ?,id,max(0,?-offset),min(duration,?-offset) FROM clips
          WHERE seen=1 AND grp=? AND offset>=coalesce(
              (SELECT max(offset) FROM clips WHERE grp=? AND seen=1 AND offset<=?),0)
          AND offset<? AND offset+duration>?""",
            (event, a, b, group, group, a, b, a),
        )

    begin = end = 0
    current = None
    for g, a, b in db.execute("SELECT * FROM windows ORDER BY grp,a,b"):
        if current == g and a <= end:
            end = max(end, b)
        else:
            if current is not None:
                project(current, begin, end)
            current, begin, end = g, a, b
    if current is not None:
        project(current, begin, end)
    db.execute("DROP TABLE windows")
    return event
