from __future__ import annotations

import threading
import time
from pathlib import Path

from surveillance.index.store import IndexStore
from surveillance.jobs.runner import BoundedJobRunner, JobItem


def test_bounded_job_runner_respects_queue_bounds_and_decode_concurrency(tmp_path: Path) -> None:
    store = IndexStore(tmp_path / "jobs.sqlite")
    runner = BoundedJobRunner(
        store,
        workers=2,
        queue_factor=2,
        max_decode_workers=1,
        checkpoint_size=3,
    )
    items = [JobItem(key=f"item-{i}", payload={"idx": i}) for i in range(10)]
    job_id = runner.create_job("prefilter", items)

    active_decodes = 0
    max_observed_decodes = 0
    lock = threading.Lock()

    def worker(payload: dict, decode_sem: threading.Semaphore) -> dict:
        nonlocal active_decodes, max_observed_decodes
        with decode_sem:
            with lock:
                active_decodes += 1
                max_observed_decodes = max(max_observed_decodes, active_decodes)
            time.sleep(0.01)
            with lock:
                active_decodes -= 1
        return {"idx": payload["idx"], "ok": True}

    summary = runner.run_job(job_id, worker)
    assert summary.status == "completed"
    assert summary.completed == 10
    assert summary.failed == 0
    assert max_observed_decodes == 1
    store.close()


def test_job_runner_pause_resume_and_retry_failed_without_duplicates(tmp_path: Path) -> None:
    store = IndexStore(tmp_path / "jobs.sqlite")
    runner = BoundedJobRunner(
        store,
        workers=2,
        queue_factor=2,
        checkpoint_size=1,
        max_retries=1,
        backoff_base=0.005,
    )
    items = [JobItem(key=f"k-{i}", payload={"idx": i}) for i in range(8)]
    job_id = runner.create_job("analyze", items)

    seen_counts: dict[int, int] = {}
    flaky_once = {3}
    lock = threading.Lock()

    def worker_pause(payload: dict, _sem: threading.Semaphore) -> dict:
        idx = payload["idx"]
        with lock:
            seen_counts[idx] = seen_counts.get(idx, 0) + 1
            if len(seen_counts) >= 3:
                runner.pause()
        if idx == 5:
            raise RuntimeError("transient error")
        return {"idx": idx}

    paused_summary = runner.run_job(job_id, worker_pause)
    assert paused_summary.status == "paused"
    assert paused_summary.pending > 0

    # Resume and let item 5 fail permanently on this pass
    def worker_resume(payload: dict, _sem: threading.Semaphore) -> dict:
        idx = payload["idx"]
        with lock:
            seen_counts[idx] = seen_counts.get(idx, 0) + 1
        if idx in flaky_once or idx == 5:
            if idx in flaky_once:
                flaky_once.remove(idx)
            raise RuntimeError("fail")
        return {"idx": idx}

    resumed_summary = runner.run_job(job_id, worker_resume)
    assert resumed_summary.status == "completed_with_errors"
    assert resumed_summary.failed == 1
    assert resumed_summary.completed == 7

    # Retry only failed items
    reset_count = runner.reset_failed_items(job_id)
    assert reset_count == 1
    final_summary = runner.run_job(job_id, lambda p, _s: {"idx": p["idx"], "recovered": True})
    assert final_summary.status == "completed"
    assert final_summary.completed == 8
    assert final_summary.failed == 0
    store.close()
