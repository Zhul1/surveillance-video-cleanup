"""Loopback-only dashboard. Media is addressed only by database ID."""

import json
import mimetypes
import os
import re
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .pipeline import reasons
from .sources import signature, stamp, verify
from .storage import connect, exclusive, get, parts_for

STATIC = Path(__file__).resolve().parents[2] / "app" / "chronocam"
FILTERS = {
    "all": "1",
    "events": "exists(select 1 from parts where clip=c.id)",
    "pending": "review=''",
    "keep": "review='keep'",
    "later": "review='later'",
    "failed": "state='failed'",
}


def listing(db, query):
    status = get(db, "status", {})
    page = max(0, int(query.get("page", ["0"])[0]))
    where = FILTERS[query.get("filter", ["all"])[0]]
    rows = db.execute(
        f"""SELECT * FROM clips c WHERE seen=1 AND {where}
                         ORDER BY camera,start,id LIMIT 41 OFFSET ?""",
        (page * 40,),
    ).fetchall()
    items = []
    for row in rows[:40]:
        data = json.loads(row["result"])
        parts = parts_for(db, row["id"])
        labels = reasons(row, data, time.time(), parts)
        items.append(
            {
                "id": row["id"],
                "name": Path(row["path"]).name,
                "camera": row["camera"],
                "start": stamp(row["start"]),
                "duration": row["duration"],
                "state": row["state"],
                "error": row["error"],
                "review": row["review"],
                "codec": data.get("codec", ""),
                "labels": labels,
                "parts": parts,
            }
        )
    return {"status": status, "items": items, "more": len(rows) > 40}


def bounds(value, length):
    if not value:
        return 0, length - 1
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not match or not any(match.groups()):
        raise ValueError
    a, b = match.groups()
    lo = int(a) if a else max(0, length - int(b))
    hi = min(length - 1, int(b)) if a and b else length - 1
    if lo > hi:
        raise ValueError
    return lo, hi


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, code, mime, size):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.end_headers()

    def send_json(self, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.headers_for(200, "application/json; charset=utf-8", len(payload))
        self.wfile.write(payload)

    def media(self, db, clip):
        row = db.execute(
            "SELECT * FROM clips WHERE id=? AND seen=1", (clip,)
        ).fetchone()
        if not row:
            return self.send_error(404)
        cfg = get(db, "config")
        path = verify(Path(cfg["root"]), cfg["device"], row)
        length = row["size"]
        value = self.headers.get("Range")
        try:
            lo, hi = bounds(value, length)
        except ValueError:
            return self.send_error(416)
        with path.open("rb") as file:
            if signature(os.fstat(file.fileno())) != row["sig"]:
                raise ValueError("源片已变化")
            file.seek(lo)
            self.send_response(206 if value else 200)
            if value:
                self.send_header("Content-Range", f"bytes {lo}-{hi}/{length}")
            self.send_header(
                "Content-Type",
                mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            )
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(hi - lo + 1))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.end_headers()
            while lo <= hi:
                chunk = file.read(min(256 * 1024, hi - lo + 1))
                if not chunk:
                    break
                self.wfile.write(chunk)
                lo += len(chunk)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send_error(403)
        url = urlsplit(self.path)
        if url.path == "/favicon.ico":
            return self.headers_for(204, "image/x-icon", 0)
        files = {"/": "index.html", "/cam.css": "cam.css", "/cam.js": "cam.js"}
        try:
            if url.path in files:
                name = files[url.path]
                payload = (STATIC / name).read_bytes()
                mime = {
                    "html": "text/html",
                    "js": "text/javascript",
                    "css": "text/css",
                }[name.split(".")[-1]]
                self.headers_for(200, mime + "; charset=utf-8", len(payload))
                return self.wfile.write(payload)
            with closing(connect(self.server.work)) as db:
                if url.path == "/api":
                    db.execute("BEGIN")
                    return self.send_json(listing(db, parse_qs(url.query)))
                match = re.fullmatch(r"/video/(\d+)", url.path)
                if match:
                    return self.media(db, int(match[1]))
                self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, ValueError, KeyError, OverflowError, sqlite3.Error):
            self.send_error(409)

    def do_POST(self):
        if (
            self.path != "/review"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 512:
                raise ValueError
            obj = json.loads(self.rfile.read(size))
            if type(obj["id"]) is not int or obj["review"] not in ("keep", "later", ""):
                raise ValueError
            with closing(connect(self.server.work)) as db, exclusive(self.server.work):
                if get(db, "status")["phase"] not in ("完成", "部分异常"):
                    raise ValueError
                row = db.execute(
                    "SELECT path,sig FROM clips WHERE id=? AND seen=1 AND state='done'",
                    (obj["id"],),
                ).fetchone()
                if not row:
                    raise ValueError
                cfg = get(db, "config")
                verify(Path(cfg["root"]), cfg["device"], row)
                db.execute(
                    "UPDATE clips SET review=? WHERE id=?", (obj["review"], obj["id"])
                )
                db.commit()
            self.send_json({"ok": True})
        except (OSError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error):
            self.send_error(409)


def create_server(work, port=8788):
    with closing(connect(work)):
        pass
    if not 0 <= port <= 65535:
        raise ValueError("端口无效")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.work = work
    server.host = f"127.0.0.1:{server.server_port}"
    return server


def serve(work, port):
    with create_server(work, port) as server:
        print(f"ChronoCam · http://{server.host}", flush=True)
        server.serve_forever()
