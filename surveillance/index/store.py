"""Local SQLite index, incremental cache validation, and query/export helpers.

Implements IDX-01 (persistent local SQLite storage for videos, analysis cache,
events, manual decisions, jobs, batches, and receipts) and IDX-02 (stable video
identity decoupled from path, rule/model/sampling cache invalidation, move
relinking, and disconnect-safe handling).
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from surveillance.safety.paths import local_file, open_output

SCHEMA_VERSION = 1

_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS videos (
    video_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    camera TEXT NOT NULL,
    local_path TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    ctime_ns INTEGER NOT NULL,
    dev INTEGER NOT NULL DEFAULT 0,
    ino INTEGER NOT NULL DEFAULT 0,
    content_digest TEXT NOT NULL DEFAULT '',
    duration REAL,
    start_time TEXT NOT NULL DEFAULT '',
    end_time TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    last_seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_videos_scope_camera ON videos(scope, camera);
CREATE INDEX IF NOT EXISTS idx_videos_digest ON videos(content_digest);
CREATE INDEX IF NOT EXISTS idx_videos_time ON videos(start_time, end_time);

CREATE TABLE IF NOT EXISTS analysis_cache (
    video_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    model_version TEXT NOT NULL,
    sample_params TEXT NOT NULL,
    features_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    star_rating INTEGER NOT NULL,
    decision TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (video_id, rule_version, model_version, sample_params),
    FOREIGN KEY (video_id) REFERENCES videos(video_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_analysis_decision ON analysis_cache(decision, star_rating);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    camera TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    clip_count INTEGER NOT NULL,
    protection_reasons_json TEXT NOT NULL,
    has_gap INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manual_decisions (
    video_id TEXT PRIMARY KEY,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    rule_version TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL,
    FOREIGN KEY (video_id) REFERENCES videos(video_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    total_items INTEGER NOT NULL DEFAULT 0,
    completed_items INTEGER NOT NULL DEFAULT 0,
    failed_items INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_items (
    job_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (job_id, item_key),
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    item_count INTEGER NOT NULL,
    status TEXT NOT NULL,
    batch_dir TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES batches(batch_id) ON DELETE CASCADE
);
"""


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def compute_partial_digest(path: Path, chunk_bytes: int = 65536) -> str:
    """Compute a fast, deterministic content digest (head + tail + size)."""
    size = path.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    with path.open("rb") as handle:
        head = handle.read(chunk_bytes)
        h.update(head)
        if size > chunk_bytes:
            handle.seek(max(chunk_bytes, size - chunk_bytes))
            h.update(handle.read(chunk_bytes))
    return h.hexdigest()


@dataclass(frozen=True)
class VideoSnapshot:
    scope: str
    camera: str
    local_path: str
    size_bytes: int
    mtime_ns: int
    ctime_ns: int
    dev: int = 0
    ino: int = 0
    content_digest: str = ""
    duration: float | None = None
    start_time: str = ""
    end_time: str = ""


@dataclass(frozen=True)
class CachePlan:
    action: str  # reuse_all | reuse_features | recompute | moved_relink
    video_id: str
    reason: str
    cached_features: dict[str, Any] | None = None


class IndexStore:
    """Local SQLite store for surveillance inventory, cache, jobs, and batches."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = local_file(db_path) if db_path.exists() else db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "IndexStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def upsert_video(self, snap: VideoSnapshot, *, video_id: str | None = None) -> str:
        """Insert or update a video record, returning its stable video_id."""
        now = _now_iso()
        existing = self._conn.execute(
            "SELECT video_id, size_bytes, mtime_ns, content_digest FROM videos WHERE local_path = ?",
            (snap.local_path,),
        ).fetchone()
        if existing is not None:
            vid = existing["video_id"]
            self._conn.execute(
                """
                UPDATE videos
                SET scope = ?, camera = ?, size_bytes = ?, mtime_ns = ?, ctime_ns = ?,
                    dev = ?, ino = ?, content_digest = ?, duration = COALESCE(?, duration),
                    start_time = CASE WHEN ? != '' THEN ? ELSE start_time END,
                    end_time = CASE WHEN ? != '' THEN ? ELSE end_time END,
                    status = 'active', last_seen_at = ?
                WHERE video_id = ?
                """,
                (
                    snap.scope,
                    snap.camera,
                    snap.size_bytes,
                    snap.mtime_ns,
                    snap.ctime_ns,
                    snap.dev,
                    snap.ino,
                    snap.content_digest,
                    snap.duration,
                    snap.start_time,
                    snap.start_time,
                    snap.end_time,
                    snap.end_time,
                    now,
                    vid,
                ),
            )
            self._conn.commit()
            return vid

        # Check if an existing missing/active record moved to this path by content_digest
        if snap.content_digest:
            moved = self._conn.execute(
                "SELECT video_id FROM videos WHERE content_digest = ? AND size_bytes = ? LIMIT 1",
                (snap.content_digest, snap.size_bytes),
            ).fetchone()
            if moved is not None:
                vid = moved["video_id"]
                self._conn.execute(
                    """
                    UPDATE videos
                    SET scope = ?, camera = ?, local_path = ?, mtime_ns = ?, ctime_ns = ?,
                        dev = ?, ino = ?, status = 'active', last_seen_at = ?
                    WHERE video_id = ?
                    """,
                    (
                        snap.scope,
                        snap.camera,
                        snap.local_path,
                        snap.mtime_ns,
                        snap.ctime_ns,
                        snap.dev,
                        snap.ino,
                        now,
                        vid,
                    ),
                )
                self._conn.commit()
                return vid

        vid = video_id or uuid.uuid4().hex
        self._conn.execute(
            """
            INSERT INTO videos (
                video_id, scope, camera, local_path, size_bytes, mtime_ns, ctime_ns,
                dev, ino, content_digest, duration, start_time, end_time, status, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
            """,
            (
                vid,
                snap.scope,
                snap.camera,
                snap.local_path,
                snap.size_bytes,
                snap.mtime_ns,
                snap.ctime_ns,
                snap.dev,
                snap.ino,
                snap.content_digest,
                snap.duration,
                snap.start_time,
                snap.end_time,
                now,
            ),
        )
        self._conn.commit()
        return vid

    def mark_scope_disconnected(self, scope: str) -> int:
        """Mark videos in a disconnected scope without deleting records or decisions."""
        cur = self._conn.execute(
            "UPDATE videos SET status = 'disconnected' WHERE scope = ? AND status = 'active'",
            (scope,),
        )
        self._conn.commit()
        return cur.rowcount

    def save_analysis(
        self,
        video_id: str,
        *,
        rule_version: str,
        model_version: str,
        sample_params: str,
        features: dict[str, Any],
        metrics: dict[str, Any],
        star_rating: int,
        decision: str,
        reasons: list[str],
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO analysis_cache (
                video_id, rule_version, model_version, sample_params,
                features_json, metrics_json, star_rating, decision, reasons_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                video_id,
                rule_version,
                model_version,
                sample_params,
                json.dumps(features, ensure_ascii=False, sort_keys=True),
                json.dumps(metrics, ensure_ascii=False, sort_keys=True),
                int(star_rating),
                decision,
                json.dumps(reasons, ensure_ascii=False),
                _now_iso(),
            ),
        )
        self._conn.commit()

    def plan_incremental(
        self,
        snap: VideoSnapshot,
        *,
        rule_version: str,
        model_version: str,
        sample_params: str,
    ) -> CachePlan:
        """Determine whether to reuse cache, reuse features, relink move, or recompute."""
        by_path = self._conn.execute(
            "SELECT * FROM videos WHERE local_path = ?",
            (snap.local_path,),
        ).fetchone()

        if by_path is None:
            if snap.content_digest:
                by_digest = self._conn.execute(
                    "SELECT * FROM videos WHERE content_digest = ? AND size_bytes = ? LIMIT 1",
                    (snap.content_digest, snap.size_bytes),
                ).fetchone()
                if by_digest is not None:
                    vid = self.upsert_video(snap)
                    return CachePlan(
                        action="moved_relink",
                        video_id=vid,
                        reason="matched_content_digest_after_move",
                    )
            vid = self.upsert_video(snap)
            return CachePlan(action="recompute", video_id=vid, reason="new_video")

        same_file = (
            by_path["size_bytes"] == snap.size_bytes
            and by_path["mtime_ns"] == snap.mtime_ns
            and (
                not snap.content_digest
                or not by_path["content_digest"]
                or by_path["content_digest"] == snap.content_digest
            )
        )
        vid = by_path["video_id"]
        if not same_file:
            # Same-path replacement: update metadata and invalidate prior cache for this video_id
            self._conn.execute("DELETE FROM analysis_cache WHERE video_id = ?", (vid,))
            self.upsert_video(snap)
            return CachePlan(action="recompute", video_id=vid, reason="same_path_replaced")

        self.upsert_video(snap)
        exact = self._conn.execute(
            """
            SELECT * FROM analysis_cache
            WHERE video_id = ? AND rule_version = ? AND model_version = ? AND sample_params = ?
            """,
            (vid, rule_version, model_version, sample_params),
        ).fetchone()
        if exact is not None:
            return CachePlan(
                action="reuse_all",
                video_id=vid,
                reason="exact_cache_hit",
                cached_features=json.loads(exact["features_json"]),
            )

        reusable_features = self._conn.execute(
            """
            SELECT features_json FROM analysis_cache
            WHERE video_id = ? AND model_version = ? AND sample_params = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (vid, model_version, sample_params),
        ).fetchone()
        if reusable_features is not None:
            return CachePlan(
                action="reuse_features",
                video_id=vid,
                reason="rule_version_changed_only",
                cached_features=json.loads(reusable_features["features_json"]),
            )

        return CachePlan(action="recompute", video_id=vid, reason="model_or_sampling_changed")

    def set_manual_decision(
        self, video_id: str, decision: str, *, reason: str = "", rule_version: str = ""
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO manual_decisions (
                video_id, decision, reason, rule_version, decided_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (video_id, decision, reason, rule_version, _now_iso()),
        )
        self._conn.commit()

    def get_manual_decision(self, video_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM manual_decisions WHERE video_id = ?", (video_id,)
        ).fetchone()
        return dict(row) if row is not None else None

    def save_event(
        self,
        *,
        event_id: str,
        scope: str,
        camera: str,
        start_time: str,
        end_time: str,
        clip_count: int,
        protection_reasons: list[str],
        has_gap: bool = False,
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO events (
                event_id, scope, camera, start_time, end_time,
                clip_count, protection_reasons_json, has_gap, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                scope,
                camera,
                start_time,
                end_time,
                int(clip_count),
                json.dumps(protection_reasons, ensure_ascii=False),
                1 if has_gap else 0,
                _now_iso(),
            ),
        )
        self._conn.commit()

    def register_batch(
        self,
        *,
        batch_id: str,
        action: str,
        manifest_sha256: str,
        item_count: int,
        status: str,
        batch_dir: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO batches (
                batch_id, action, manifest_sha256, item_count, status, batch_dir, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (batch_id, action, manifest_sha256, int(item_count), status, batch_dir, _now_iso()),
        )
        self._conn.commit()

    def add_receipt(self, *, batch_id: str, event_type: str, detail: dict[str, Any]) -> str:
        receipt_id = uuid.uuid4().hex
        self._conn.execute(
            """
            INSERT INTO receipts (receipt_id, batch_id, event_type, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (receipt_id, batch_id, event_type, json.dumps(detail, ensure_ascii=False), _now_iso()),
        )
        self._conn.commit()
        return receipt_id

    def query_videos(
        self,
        *,
        scope: str | None = None,
        camera: str | None = None,
        start_after: str | None = None,
        end_before: str | None = None,
        decision: str | None = None,
        manual_decision: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query indexed videos joined with latest analysis and manual decisions."""
        clauses: list[str] = []
        params: list[Any] = []
        if scope is not None:
            clauses.append("v.scope = ?")
            params.append(scope)
        if camera is not None:
            clauses.append("v.camera = ?")
            params.append(camera)
        if start_after is not None:
            clauses.append("v.start_time >= ?")
            params.append(start_after)
        if end_before is not None:
            clauses.append("v.end_time <= ?")
            params.append(end_before)
        if status is not None:
            clauses.append("v.status = ?")
            params.append(status)
        if decision is not None:
            clauses.append("a.decision = ?")
            params.append(decision)
        if manual_decision is not None:
            clauses.append("m.decision = ?")
            params.append(manual_decision)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
        SELECT
            v.*,
            a.rule_version,
            a.model_version,
            a.star_rating,
            a.decision AS analysis_decision,
            a.reasons_json,
            m.decision AS manual_decision,
            m.reason AS manual_reason
        FROM videos v
        LEFT JOIN analysis_cache a ON a.video_id = v.video_id
            AND a.created_at = (
                SELECT MAX(a2.created_at) FROM analysis_cache a2 WHERE a2.video_id = v.video_id
            )
        LEFT JOIN manual_decisions m ON m.video_id = v.video_id
        {where_sql}
        ORDER BY v.scope, v.start_time, v.local_path
        """
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def export_summary(self) -> dict[str, Any]:
        """Return aggregate counts consistent with detail queries."""
        total = self._conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        by_scope = {
            row["scope"]: row["cnt"]
            for row in self._conn.execute(
                "SELECT scope, COUNT(*) AS cnt FROM videos GROUP BY scope"
            ).fetchall()
        }
        by_status = {
            row["status"]: row["cnt"]
            for row in self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM videos GROUP BY status"
            ).fetchall()
        }
        by_manual = {
            row["decision"]: row["cnt"]
            for row in self._conn.execute(
                "SELECT decision, COUNT(*) AS cnt FROM manual_decisions GROUP BY decision"
            ).fetchall()
        }
        return {
            "total_videos": total,
            "by_scope": by_scope,
            "by_status": by_status,
            "by_manual_decision": by_manual,
        }

    def export_reports(self, out_dir: Path, **query_filters: Any) -> dict[str, Path]:
        """Export CSV, JSON, and Markdown reports into a local output directory."""
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = self.query_videos(**query_filters)
        summary = self.export_summary()

        csv_path = out_dir / "index-videos.csv"
        fieldnames = [
            "video_id",
            "scope",
            "camera",
            "local_path",
            "size_bytes",
            "status",
            "start_time",
            "end_time",
            "star_rating",
            "analysis_decision",
            "manual_decision",
        ]
        with open_output(csv_path) as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: row.get(key, "") for key in fieldnames})

        json_path = out_dir / "index-summary.json"
        with open_output(json_path) as handle:
            json.dump({"summary": summary, "count": len(rows), "rows": rows}, handle, ensure_ascii=False, indent=2)

        md_path = out_dir / "index-report.md"
        lines = [
            "# 本地索引盘点报告",
            "",
            f"- 索引录像总数：{summary['total_videos']}",
            f"- 当前查询导出数：{len(rows)}",
            f"- 房间分布：{json.dumps(summary['by_scope'], ensure_ascii=False)}",
            f"- 状态分布：{json.dumps(summary['by_status'], ensure_ascii=False)}",
            f"- 人工决定：{json.dumps(summary['by_manual_decision'], ensure_ascii=False)}",
        ]
        with open_output(md_path) as handle:
            handle.write("\n".join(lines) + "\n")

        return {"csv": csv_path, "json": json_path, "markdown": md_path}
