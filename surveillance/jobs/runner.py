"""Bounded-queue job runner backed by IndexStore SQLite checkpoints (JOB-01).

Supports:
- Bounded in-flight queue (``queue_factor * workers``, default 3x within 2-4x range)
- Separate decode concurrency semaphore (``max_decode_workers``)
- Batch checkpointing to SQLite so interrupted jobs resume without duplicates
- Cooperative ``pause()`` and ``stop()`` (no new items dispatched once requested)
- Per-item retry with exponential backoff and ``retry_failed()``
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from surveillance.index.store import IndexStore


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


@dataclass(frozen=True)
class JobItem:
    key: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class JobSummary:
    job_id: str
    status: str
    total: int
    completed: int
    failed: int
    pending: int


class BoundedJobRunner:
    """Execute staged items with bounded queue, checkpoints, and retry/pause/stop."""

    def __init__(
        self,
        store: IndexStore,
        *,
        workers: int = 4,
        queue_factor: int = 3,
        max_decode_workers: int | None = None,
        checkpoint_size: int = 20,
        max_retries: int = 2,
        backoff_base: float = 0.05,
    ) -> None:
        if workers < 1:
            raise ValueError("workers must be positive")
        if not (1 <= queue_factor <= 8):
            raise ValueError("queue_factor must be between 1 and 8")
        self.store = store
        self.workers = workers
        self.max_in_flight = workers * queue_factor
        self.decode_semaphore = threading.Semaphore(max_decode_workers or workers)
        self.checkpoint_size = max(1, checkpoint_size)
        self.max_retries = max(0, max_retries)
        self.backoff_base = max(0.0, backoff_base)
        self._pause_event = threading.Event()
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

    def pause(self) -> None:
        self._pause_event.set()

    def stop(self) -> None:
        self._stop_event.set()

    def create_job(
        self,
        job_type: str,
        items: Iterable[JobItem],
        *,
        job_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> str:
        jid = job_id or uuid.uuid4().hex
        item_list = list(items)
        now = _now_iso()
        conn = self.store._conn
        conn.execute(
            """
            INSERT INTO jobs (job_id, job_type, status, total_items, completed_items, failed_items, config_json, created_at, updated_at)
            VALUES (?, ?, 'pending', ?, 0, 0, ?, ?, ?)
            """,
            (jid, job_type, len(item_list), json.dumps(config or {}), now, now),
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO job_items (job_id, item_key, payload_json, status, attempts, last_error, result_json, updated_at)
            VALUES (?, ?, ?, 'pending', 0, '', '{}', ?)
            """,
            [(jid, item.key, json.dumps(item.payload, ensure_ascii=False), now) for item in item_list],
        )
        conn.commit()
        return jid

    def reset_failed_items(self, job_id: str) -> int:
        """Reset only failed items back to pending for targeted retry."""
        now = _now_iso()
        conn = self.store._conn
        cur = conn.execute(
            "UPDATE job_items SET status = 'pending', updated_at = ? WHERE job_id = ? AND status = 'failed'",
            (now, job_id),
        )
        conn.execute(
            "UPDATE jobs SET status = 'pending', failed_items = 0, updated_at = ? WHERE job_id = ?",
            (now, job_id),
        )
        conn.commit()
        return cur.rowcount

    def _run_one(
        self,
        item_key: str,
        payload: dict[str, Any],
        worker_fn: Callable[[dict[str, Any], threading.Semaphore], dict[str, Any]],
        prior_attempts: int,
    ) -> tuple[str, str, int, str, dict[str, Any]]:
        attempts = prior_attempts
        last_error = ""
        for retry_idx in range(self.max_retries + 1):
            if self._stop_event.is_set() or self._pause_event.is_set():
                return item_key, "pending", attempts, last_error, {}
            attempts += 1
            try:
                result = worker_fn(payload, self.decode_semaphore)
                return item_key, "done", attempts, "", result
            except Exception as exc:
                last_error = repr(exc)
                if retry_idx < self.max_retries and self.backoff_base > 0:
                    time.sleep(self.backoff_base * (2**retry_idx))
        return item_key, "failed", attempts, last_error, {}

    def _flush_checkpoint(
        self,
        job_id: str,
        updates: list[tuple[str, str, int, str, dict[str, Any]]],
    ) -> None:
        if not updates:
            return
        now = _now_iso()
        conn = self.store._conn
        with self._lock:
            conn.executemany(
                """
                UPDATE job_items
                SET status = ?, attempts = ?, last_error = ?, result_json = ?, updated_at = ?
                WHERE job_id = ? AND item_key = ?
                """,
                [
                    (status, attempts, err, json.dumps(res, ensure_ascii=False), now, job_id, key)
                    for key, status, attempts, err, res in updates
                ],
            )
            counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_cnt,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_cnt
                FROM job_items WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            conn.execute(
                "UPDATE jobs SET completed_items = ?, failed_items = ?, updated_at = ? WHERE job_id = ?",
                (counts["done_cnt"] or 0, counts["failed_cnt"] or 0, now, job_id),
            )
            conn.commit()

    def run_job(
        self,
        job_id: str,
        worker_fn: Callable[[dict[str, Any], threading.Semaphore], dict[str, Any]],
    ) -> JobSummary:
        """Run or resume a job until completion, pause, or stop."""
        self._pause_event.clear()
        self._stop_event.clear()
        conn = self.store._conn
        conn.execute(
            "UPDATE jobs SET status = 'running', updated_at = ? WHERE job_id = ?",
            (_now_iso(), job_id),
        )
        conn.commit()

        rows = conn.execute(
            "SELECT item_key, payload_json, attempts FROM job_items WHERE job_id = ? AND status = 'pending' ORDER BY rowid",
            (job_id,),
        ).fetchall()
        pending_iter = iter(
            (row["item_key"], json.loads(row["payload_json"]), int(row["attempts"]))
            for row in rows
        )

        in_flight: dict[Future[Any], str] = {}
        checkpoint_buf: list[tuple[str, str, int, str, dict[str, Any]]] = []
        exhausted = False

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            while not exhausted or in_flight:
                while (
                    not exhausted
                    and len(in_flight) < self.max_in_flight
                    and not self._pause_event.is_set()
                    and not self._stop_event.is_set()
                ):
                    try:
                        key, payload, attempts = next(pending_iter)
                    except StopIteration:
                        exhausted = True
                        break
                    fut = pool.submit(self._run_one, key, payload, worker_fn, attempts)
                    in_flight[fut] = key

                if not in_flight:
                    break

                done_futs, _ = wait(in_flight.keys(), return_when=FIRST_COMPLETED)
                for fut in done_futs:
                    in_flight.pop(fut)
                    checkpoint_buf.append(fut.result())
                    if len(checkpoint_buf) >= self.checkpoint_size:
                        self._flush_checkpoint(job_id, checkpoint_buf)
                        checkpoint_buf.clear()

                if self._pause_event.is_set() or self._stop_event.is_set():
                    exhausted = True

        if checkpoint_buf:
            self._flush_checkpoint(job_id, checkpoint_buf)

        return self.finalize_job_status(job_id)

    def finalize_job_status(self, job_id: str) -> JobSummary:
        conn = self.store._conn
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_cnt,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_cnt,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_cnt
            FROM job_items WHERE job_id = ?
            """,
            (job_id,),
        ).fetchone()
        total = row["total"] or 0
        done_cnt = row["done_cnt"] or 0
        failed_cnt = row["failed_cnt"] or 0
        pending_cnt = row["pending_cnt"] or 0

        if self._stop_event.is_set():
            status = "stopped"
        elif self._pause_event.is_set():
            status = "paused"
        elif pending_cnt == 0 and failed_cnt == 0:
            status = "completed"
        elif pending_cnt == 0 and failed_cnt > 0:
            status = "completed_with_errors"
        else:
            status = "paused"

        conn.execute(
            "UPDATE jobs SET status = ?, completed_items = ?, failed_items = ?, updated_at = ? WHERE job_id = ?",
            (status, done_cnt, failed_cnt, _now_iso(), job_id),
        )
        conn.commit()
        return JobSummary(
            job_id=job_id,
            status=status,
            total=total,
            completed=done_cnt,
            failed=failed_cnt,
            pending=pending_cnt,
        )
