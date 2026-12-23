from __future__ import annotations

import csv
import json
from pathlib import Path

from surveillance.index.store import IndexStore, VideoSnapshot, compute_partial_digest


def _make_video_file(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _snap_for(path: Path, *, scope: str = "bedroom", camera: str = "cam1") -> VideoSnapshot:
    st = path.stat()
    return VideoSnapshot(
        scope=scope,
        camera=camera,
        local_path=str(path),
        size_bytes=st.st_size,
        mtime_ns=st.st_mtime_ns,
        ctime_ns=st.st_ctime_ns,
        dev=st.st_dev,
        ino=st.st_ino,
        content_digest=compute_partial_digest(path),
        duration=60.0,
        start_time="2026-08-01T00:00:00+08:00",
        end_time="2026-08-01T00:01:00+08:00",
    )


def test_index_store_persistence_queries_and_exports(tmp_path: Path) -> None:
    db_path = tmp_path / "index.sqlite"
    clip_a = _make_video_file(tmp_path / "clips" / "bedroom" / "a.mp4", b"A" * 2048)
    clip_b = _make_video_file(tmp_path / "clips" / "living" / "b.mp4", b"B" * 4096)

    with IndexStore(db_path) as store:
        vid_a = store.upsert_video(_snap_for(clip_a, scope="bedroom", camera="cam_bed"))
        vid_b = store.upsert_video(_snap_for(clip_b, scope="living", camera="cam_liv"))
        store.save_analysis(
            vid_a,
            rule_version="v2.1",
            model_version="mp_v1",
            sample_params="8x4",
            features={"motion": 0.001},
            metrics={"privacy": 0.9},
            star_rating=5,
            decision="five_star_candidate",
            reasons=["privacy_occlusion"],
        )
        store.save_analysis(
            vid_b,
            rule_version="v2.1",
            model_version="mp_v1",
            sample_params="8x4",
            features={"motion": 0.2},
            metrics={"privacy": 0.1},
            star_rating=1,
            decision="permanent_protect",
            reasons=["person_detected"],
        )
        store.set_manual_decision(vid_a, "keep", reason="family_moment", rule_version="v2.1")

    # Reopen from disk to verify persistence across restarts
    with IndexStore(db_path) as store:
        bedroom_rows = store.query_videos(scope="bedroom", manual_decision="keep")
        assert len(bedroom_rows) == 1
        assert bedroom_rows[0]["video_id"] == vid_a
        assert bedroom_rows[0]["star_rating"] == 5

        summary = store.export_summary()
        assert summary["total_videos"] == 2
        assert summary["by_scope"] == {"bedroom": 1, "living": 1}

        exported = store.export_reports(tmp_path / "export")
        assert exported["csv"].exists()
        assert exported["json"].exists()
        assert exported["markdown"].exists()
        with exported["csv"].open(encoding="utf-8") as handle:
            csv_rows = list(csv.DictReader(handle))
        json_data = json.loads(exported["json"].read_text(encoding="utf-8"))
        assert len(csv_rows) == json_data["count"] == 2


def test_incremental_cache_invalidation_move_relink_and_disconnect(tmp_path: Path) -> None:
    db_path = tmp_path / "index.sqlite"
    clip = _make_video_file(tmp_path / "clips" / "bedroom" / "c.mp4", b"ORIGINAL_VIDEO_CONTENT" * 200)

    with IndexStore(db_path) as store:
        snap1 = _snap_for(clip)
        plan1 = store.plan_incremental(
            snap1, rule_version="r1", model_version="m1", sample_params="s1"
        )
        assert plan1.action == "recompute"
        assert plan1.reason == "new_video"

        store.save_analysis(
            plan1.video_id,
            rule_version="r1",
            model_version="m1",
            sample_params="s1",
            features={"motion_avg": 0.002, "entropy": 3.5},
            metrics={"score": 0.1},
            star_rating=4,
            decision="review_candidate",
            reasons=["low_motion"],
        )
        store.set_manual_decision(plan1.video_id, "keep", reason="child_sleeping")

        # 1. Unchanged file + same versions -> exact cache hit
        plan2 = store.plan_incremental(
            snap1, rule_version="r1", model_version="m1", sample_params="s1"
        )
        assert plan2.action == "reuse_all"

        # 2. Rule version only changed -> reuse features without re-decoding
        plan3 = store.plan_incremental(
            snap1, rule_version="r2", model_version="m1", sample_params="s1"
        )
        assert plan3.action == "reuse_features"
        assert plan3.cached_features == {"motion_avg": 0.002, "entropy": 3.5}

        # 3. Same-path replacement -> must recompute and invalidate old cache
        clip.write_bytes(b"REPLACED_VIDEO_CONTENT_DIFFERENT_SIZE" * 220)
        snap_replaced = _snap_for(clip)
        plan4 = store.plan_incremental(
            snap_replaced, rule_version="r1", model_version="m1", sample_params="s1"
        )
        assert plan4.action == "recompute"
        assert plan4.reason == "same_path_replaced"

        # 4. File moved -> relink by content digest and preserve manual decision
        moved_path = tmp_path / "clips" / "bedroom" / "archive" / "c.mp4"
        moved_path.parent.mkdir(parents=True, exist_ok=True)
        clip.rename(moved_path)
        snap_moved = _snap_for(moved_path)
        plan5 = store.plan_incremental(
            snap_moved, rule_version="r1", model_version="m1", sample_params="s1"
        )
        assert plan5.action == "moved_relink"
        assert plan5.video_id == plan1.video_id
        assert store.get_manual_decision(plan5.video_id)["decision"] == "keep"

        # 5. Disconnect safety: marks disconnected without deleting records
        updated = store.mark_scope_disconnected("bedroom")
        assert updated == 1
        assert len(store.query_videos(scope="bedroom", status="disconnected")) == 1
