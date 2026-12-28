import io
import json
import tempfile
import unittest
import shutil
import errno
import os
import subprocess
import sys
import threading
import time
from unittest.mock import Mock, patch
from pathlib import Path

import app.server as server
from app.server import (
    analyze_folder,
    choose_folder,
    control_analyze_job,
    create_server,
    delete_selected,
    get_analyze_job,
    infer_date_from_path,
    mean_abs_difference,
    open_folder,
    organize_folder,
    start_analyze_job,
)


class ServerWorkflowTest(unittest.TestCase):
    def test_analyze_includes_files_equal_to_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "2024010100_equal.mp4"
            video.write_bytes(b"x" * 1024)

            result = analyze_folder(base, threshold_mb=1024 / (1024 * 1024))

            self.assertEqual(result["summary"]["match_count"], 1)
            self.assertEqual(result["matches"][0]["path"], str(video))
            self.assertEqual(result["matches"][0]["match_reasons"], ["size"])
            self.assertTrue(result["dry_run"])
            self.assertFalse(result["executable"])
            self.assertNotIn("candidates", result)

    def test_size_filter_can_be_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "2024010100_small.mp4"
            video.write_bytes(b"x" * 10)

            result = analyze_folder(base, threshold_mb=1.0, use_size_filter=False)

            self.assertEqual(result["summary"]["match_count"], 0)

    def test_common_surveillance_formats_are_analyzed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in [
                "ch01_20240401120000.dav",
                "reolink_2024-04-01_12-10-00.asf",
                "tapo_2024_04_01_121500.ts",
            ]:
                (base / name).write_bytes(b"x")

            result = analyze_folder(base, threshold_mb=1.0)

            self.assertEqual(result["summary"]["video_count"], 3)
            self.assertEqual(result["summary"]["extension_counts"][".dav"], 1)
            self.assertEqual(result["summary"]["extension_counts"][".asf"], 1)
            self.assertEqual(result["summary"]["extension_counts"][".ts"], 1)

    def test_infers_common_camera_date_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "FrontDoor_2024-04-02_13-14-15.mp4"
            video.write_bytes(b"x")

            self.assertEqual(infer_date_from_path(video).strftime("%Y-%m-%d %H:%M:%S"), "2024-04-02 13:14:15")

    def test_protected_keywords_prevent_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            protected = base / "alarm_2024010100.mp4"
            normal = base / "normal_2024010100.mp4"
            protected.write_bytes(b"x")
            normal.write_bytes(b"x")

            result = analyze_folder(base, threshold_mb=1.0, protected_keywords=["alarm"])

            self.assertEqual(result["summary"]["match_count"], 1)
            self.assertEqual(result["summary"]["protected_count"], 1)
            self.assertEqual(Path(result["matches"][0]["path"]).name, "normal_2024010100.mp4")

    def test_retention_filter_marks_old_recordings(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_video = base / "old_2020010100.mp4"
            old_video.write_bytes(b"x" * 1024 * 1024 * 2)
            old_time = time.time() - 400 * 24 * 60 * 60
            os.utime(old_video, (old_time, old_time))

            result = analyze_folder(
                base,
                threshold_mb=1.0,
                use_retention_filter=True,
                retention_days=180,
            )

            self.assertEqual(result["summary"]["match_count"], 1)
            self.assertIn("old", result["matches"][0]["match_reasons"])

    def test_async_analyze_job_reports_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "2024010100_a.mp4").write_bytes(b"x" * 10)
            (base / "2024010101_b.mp4").write_bytes(b"x" * 2048)

            status = start_analyze_job(
                base,
                threshold_mb=16 / (1024 * 1024),
                use_size_filter=True,
                use_static_filter=False,
                static_threshold=2.0,
            )
            job_id = status["job_id"]

            for _ in range(40):
                status = get_analyze_job(job_id)
                if status["state"] == "done":
                    break
                time.sleep(0.05)

            self.assertEqual(status["state"], "done")
            self.assertEqual(status["processed"], 2)
            self.assertEqual(status["remaining"], 0)
            self.assertEqual(status["result"]["summary"]["match_count"], 1)

    def test_async_analyze_job_can_pause_resume_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for index in range(12):
                (base / f"20240101{index:02d}_clip.mp4").write_bytes(b"x" * 10)

            original_build_entry = server.build_entry

            def slow_build_entry(*args, **kwargs):
                time.sleep(0.03)
                return original_build_entry(*args, **kwargs)

            with patch("app.server.build_entry", side_effect=slow_build_entry):
                status = start_analyze_job(
                    base,
                    threshold_mb=1.0,
                    use_size_filter=True,
                    use_static_filter=False,
                    static_threshold=2.0,
                )
                job_id = status["job_id"]

                control_analyze_job(job_id, "pause")
                for _ in range(40):
                    status = get_analyze_job(job_id)
                    if status["state"] == "paused":
                        break
                    time.sleep(0.05)

                self.assertEqual(status["state"], "paused")

                control_analyze_job(job_id, "resume")
                resumed = get_analyze_job(job_id)
                self.assertEqual(resumed["state"], "running")

                control_analyze_job(job_id, "stop")
                for _ in range(40):
                    status = get_analyze_job(job_id)
                    if status["state"] == "stopped":
                        break
                    time.sleep(0.05)

            self.assertEqual(status["state"], "stopped")
            self.assertLess(status["processed"], status["total"])
            self.assertIsNotNone(status["result"])
            self.assertEqual(status["result"]["summary"]["video_count"], 12)
            self.assertEqual(status["result"]["summary"]["analyzed_count"], status["processed"])

    def test_mean_abs_difference(self):
        self.assertEqual(mean_abs_difference(bytes([0, 10, 255]), bytes([0, 20, 250])), 5.0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg and ffprobe are required")
    def test_static_filter_marks_unchanged_video_as_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "2024010100_static.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=64x64:d=1:r=2",
                    "-pix_fmt",
                    "yuv420p",
                    str(video),
                ],
                check=True,
            )

            result = analyze_folder(
                base,
                threshold_mb=0.0001,
                use_size_filter=False,
                use_static_filter=True,
                static_threshold=0.5,
            )

            self.assertEqual(result["summary"]["match_count"], 1)
            self.assertIn("static", result["matches"][0]["match_reasons"])
            self.assertLessEqual(result["matches"][0]["static_score"], 0.5)

    def test_organize_previews_year_month_day_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "2024010100_clip.mp4"
            video.write_bytes(b"video")

            result = organize_folder(base)

            expected = base / "2024" / "202401" / "20240101" / video.name
            self.assertEqual(result["moved_count"], 0)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["preview"], [{"from": str(video), "to": str(expected)}])
            self.assertFalse(expected.parent.exists())
            self.assertTrue(video.exists())

    def test_organize_can_group_by_month(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            video = base / "2024010100_clip.dav"
            video.write_bytes(b"video")

            result = organize_folder(base, granularity="month")

            expected = base / "2024" / "202401" / video.name
            self.assertEqual(result["moved_count"], 0)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["preview"], [{"from": str(video), "to": str(expected)}])
            self.assertFalse(expected.parent.exists())
            self.assertTrue(video.exists())

    def test_delete_selected_only_counts_submissions(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside_tmp:
            base = Path(tmp).resolve()
            video = base / "clip.mp4"
            outside = Path(outside_tmp).resolve() / "outside.mp4"
            video.write_bytes(b"video")
            outside.write_bytes(b"video")

            result = delete_selected(base, [str(video), str(outside)], mode="recycle")

            self.assertEqual(result["deleted_count"], 0)
            self.assertEqual(result["skipped_count"], 2)
            self.assertTrue(video.exists())
            self.assertFalse((base / ".nas-video-cleanup-trash").exists())
            self.assertTrue(outside.exists())

    @patch("app.server.shutil.which", return_value="/usr/bin/open")
    @patch("app.server.subprocess.run")
    def test_open_folder_validates_and_uses_system_opener(self, run_mock, _which_mock):
        with tempfile.TemporaryDirectory() as tmp:
            result = open_folder(tmp)

            self.assertEqual(result["opened"], str(Path(tmp).resolve()))
            run_mock.assert_called_once()
            self.assertEqual(run_mock.call_args.args[0][:1], ["open"])

    @patch("app.server.sys.platform", "darwin")
    @patch("app.server.shutil.which", return_value="/usr/bin/osascript")
    @patch("app.server.subprocess.run")
    def test_choose_folder_returns_selected_path(self, run_mock, _which_mock):
        with tempfile.TemporaryDirectory() as tmp:
            run_mock.return_value = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=f"{tmp}\n",
                stderr="",
            )

            result = choose_folder()

            self.assertEqual(result["folder"], str(Path(tmp).resolve()))

    def test_create_server_uses_next_port_when_default_is_busy(self):
        fake_server = type("FakeServer", (), {"server_address": ("127.0.0.1", 8766)})()
        busy_error = OSError(errno.EADDRINUSE, "Address already in use")
        with patch("app.server.ThreadingHTTPServer", side_effect=[busy_error, fake_server]) as server_mock:
            server = create_server(8765, max_attempts=2)

        self.assertIs(server, fake_server)
        self.assertEqual(server_mock.call_args_list[0].args[0], ("127.0.0.1", 8765))
        self.assertEqual(server_mock.call_args_list[1].args[0], ("127.0.0.1", 8766))


def post_preview(route, payload):
    """Exercise request parsing and response without opening a socket."""
    handler = Mock()
    data = json.dumps(payload).encode()
    handler.path = route
    handler.headers = {"Content-Length": str(len(data))}
    handler.rfile = io.BytesIO(data)
    handler.wfile = io.BytesIO()
    server.AppHandler.do_POST(handler)
    return handler.send_response.call_args.args[0], json.loads(handler.wfile.getvalue())


def test_http_actions_can_never_change_recordings(tmp_path):
    clip = tmp_path / "20240101120000.mp4"
    clip.write_bytes(b"test")
    for route, mode in (("/api/organize", "move"), ("/api/delete", "delete"), ("/api/delete", "recycle")):
        payload = {"folder": str(tmp_path), "paths": [str(clip)], "mode": mode}
        status, result = post_preview(route, payload)
        assert status == 200 and result["dry_run"] and not result["executable"]
        assert result["guide"] == "docs/guides/batches.md"
        for attempt in ({"execute": True}, {"dry_run": False}, {"dry_run": "false"}):
            status, result = post_preview(route, {**payload, **attempt})
            assert status == 400 and "batches.md" in result["error"]
        assert list(tmp_path.iterdir()) == [clip]
        assert clip.read_bytes() == b"test"


def test_preview_rejects_links_conflicts_and_protected_files(tmp_path):
    base = tmp_path / "source"
    base.mkdir()
    for folder in ("#recycle", "@eaDir"):
        excluded = base / folder
        excluded.mkdir()
        (excluded / "hidden.mp4").touch()
        status, _ = post_preview("/api/analyze", {"folder": str(excluded)})
        assert status == 400
    (base / "outside.mp4").symlink_to(tmp_path / "outside.mp4")
    (tmp_path / "outside.mp4").touch()
    (base / "2024").symlink_to(tmp_path)
    for name in ("alarm_2024010100.mp4", "custom_2024010100.mp4", "2024010100.mp4"):
        (base / name).touch()
    payload = {"folder": str(base), "protected_keywords": ["custom"]}
    status, result = post_preview("/api/organize", payload)
    assert status == 200
    assert result["conflict_count"] == 1 and result["skipped_count"] == 2
    assert result["planned_count"] == 0
    status, result = post_preview("/api/analyze", payload)
    assert status == 200
    assert result["summary"]["protected_count"] == 2
    assert result["summary"]["video_count"] == 3


def test_job_completion_prunes_only_old_results(tmp_path):
    jobs = {
        "old": {"finished_at": 1.0},
        "running": {"state": "running"},
        "current": {"state": "running"},
    }
    with patch.object(server, "ANALYZE_JOBS", jobs), patch.object(server, "MAX_ANALYZE_JOBS", 1):
        server.run_analyze_job("current", tmp_path, 1.0, True, False, 2.0)
    assert set(jobs) == {"current", "running"}
    assert jobs["current"]["state"] == "done"


@unittest.skipUnless(shutil.which("node"), "Node required for the polling test")
def test_polling_recovers_after_network_failures():
    # Exercise the polling loop with mocked responses and no network.
    script = """
const assert = require('node:assert/strict');
const state = { currentAnalyzeJob: 'a', analyzePollFailures: 0 };
let outcome;
async function api(path, payload) {
  assert.equal(path, '/api/analyze/status');
  assert.equal(payload.job_id, 'a');
  if (outcome instanceof Error) throw outcome;
  return outcome;
}
const window = { setTimeout: (_, ms) => ms };
function renderProgress() {}
function addLog() {}
function t() {}
function setBusy() {}
"""
    source = (server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    script += source[source.index("async function pollAnalyze("):source.index("async function controlAnalyze(")]
    script += """
(async () => {
  for (let i = 0; i < 4; i++) {
    outcome = new Error('disconnected');
    await pollAnalyze('a');
    assert.equal(state.analyzePollFailures, 1);
    outcome = {state: 'running'};
    await pollAnalyze('a');
    assert.equal(state.analyzePollFailures, 0);
  }
  outcome = new Error('disconnected');
  for (let i = 0; i < 3; i++) await pollAnalyze('a');
  assert.equal(state.currentAnalyzeJob, 'a');
  assert.equal(state.analyzeTimer, 5000);
  outcome.status = 400;
  await pollAnalyze('a');
  assert.equal(state.currentAnalyzeJob, null);
})();
"""
    subprocess.run(["node", "-e", script], check=True, timeout=10)


def test_query_cannot_override_shared_protection():
    from surveillance.safety.policy import PROTECTED_KEYWORDS
    for keyword in (*PROTECTED_KEYWORDS, "custom"):
        assert keyword in server.protection_reasons_for(Path(f"{keyword.upper()}_2024010100.mp4"), ["custom"])


def test_stop_interrupts_collecting_phase(tmp_path):
    entered = threading.Event()
    release = threading.Event()

    def slow_iter_videos(base_dir, extensions=None, should_stop=None):
        yield tmp_path / "2024010100_a.mp4"
        entered.set()
        for _ in range(100):
            if should_stop and should_stop():
                return
            if release.wait(0.02):
                return
        yield tmp_path / "2024010100_b.mp4"

    with patch("app.server.iter_videos", side_effect=slow_iter_videos):
        status = start_analyze_job(
            tmp_path,
            threshold_mb=1.0,
            use_size_filter=True,
            use_static_filter=False,
            static_threshold=2.0,
        )
        job_id = status["job_id"]
        assert entered.wait(timeout=2.0)
        control_analyze_job(job_id, "stop")
        for _ in range(40):
            status = get_analyze_job(job_id)
            if status["state"] == "stopped":
                break
            time.sleep(0.05)
        release.set()

    assert status["state"] == "stopped", status.get("error")
    assert status["processed"] == 0


def test_stop_terminates_active_subprocess(tmp_path):
    video = tmp_path / "2024010100_a.mp4"
    video.write_bytes(b"0" * 16)
    started = threading.Event()

    def fake_build_entry(*args, **kwargs):
        started.set()
        proc_result = server.run_job_subprocess(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout=30,
        )
        assert proc_result.returncode != 0
        return server.VideoEntry(
            path=str(video),
            size_bytes=16,
            size_mb=0.0,
            extension=".mp4",
            device_hint="通用",
            age_days=0,
            modified_at="2024-01-01 00:00:00",
            inferred_date="2024-01-01",
            year="2024",
            month="202401",
            day="20240101",
            suggested_folder=str(tmp_path),
            needs_organize=False,
            protect_reasons=[],
            is_protected=False,
            is_match=False,
            match_reasons=[],
            static_score=None,
            static_checked=True,
        )

    with patch("app.server.build_entry", side_effect=fake_build_entry):
        status = start_analyze_job(
            tmp_path,
            threshold_mb=1.0,
            use_size_filter=True,
            use_static_filter=False,
            static_threshold=2.0,
        )
        job_id = status["job_id"]
        assert started.wait(timeout=2.0)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            with server.ANALYZE_JOBS_LOCK:
                has_proc = server.ANALYZE_JOBS[job_id].get("active_proc") is not None
            if has_proc:
                break
            time.sleep(0.02)
        control_analyze_job(job_id, "stop")
        for _ in range(40):
            status = get_analyze_job(job_id)
            if status["state"] == "stopped":
                break
            time.sleep(0.05)

    assert status["state"] == "stopped", status.get("error")
    assert status["processed"] == 0


@unittest.skipUnless(shutil.which("node"), "Node required for the localization test")
def test_localize_server_error_covers_authorized_directory_error():
    source = (server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    start = source.index("const serverErrorTranslations = {")
    end = source.index("const commonExtensions = [")
    snippet = source[start:end]
    loc_fn = source[source.index("function localizeServerError(message)"):source.index("function applyTheme(")]
    script = f"""
const assert = require('node:assert/strict');
let lang = 'zh';
function currentLanguage() {{ return lang; }}
{snippet}
{loc_fn}
assert.match(localizeServerError('outside authorized camera directories'), /已授权的监控目录/);
lang = 'en';
assert.match(localizeServerError('outside authorized camera directories'), /outside authorized camera directories/);
"""
    subprocess.run(["node", "-e", script], check=True, timeout=10)


def test_validate_volume_folder_requires_authorized_mount_and_rejects_links(tmp_path):
    import pytest

    with patch.object(server, "source_root", side_effect=ValueError("unauthorized")) as validate:
        with pytest.raises(ValueError, match="unauthorized"):
            server.sanitize_folder("/Volumes/fake/test")
        validate.assert_called_once_with(Path("/Volumes/fake/test"))

    share = tmp_path / "test"
    share.mkdir()
    nested_link = share / "jump"
    nested_link.symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symlink"):
        server.sanitize_folder(str(nested_link))

    regular_file = share / "clip.mp4"
    regular_file.write_bytes(b"0")
    with pytest.raises(ValueError, match="不是文件夹"):
        server.sanitize_folder(str(regular_file))

    with pytest.raises(ValueError, match="不允许扫描"):
        server.sanitize_folder(str(share / "#recycle"))


def test_analyze_supports_gte_size_operator_and_returns_diagnostics(tmp_path):
    small = tmp_path / "2024010100_small.mp4"
    large = tmp_path / "2024010101_large.mp4"
    protected_large = tmp_path / "alarm_2024010102_large.mp4"
    small.write_bytes(b"x" * (1 * 1024 * 1024))
    large.write_bytes(b"x" * (6 * 1024 * 1024))
    protected_large.write_bytes(b"x" * (8 * 1024 * 1024))

    status, result = post_preview(
        "/api/analyze",
        {"folder": str(tmp_path), "threshold_mb": 5.0, "size_operator": "gte", "use_size_filter": True},
    )
    assert status == 200
    assert result["options"]["size_operator"] == "gte"
    assert result["summary"]["video_count"] == 3
    assert result["summary"]["match_count"] == 1
    assert result["summary"]["protected_count"] == 1
    assert Path(result["matches"][0]["path"]).name == "2024010101_large.mp4"
    assert len(result["entries"]) == 3
    assert result["diagnostics"]["size_min_mb"] == 1.0
    assert result["diagnostics"]["size_max_mb"] == 8.0
    assert result["diagnostics"]["protected_keyword_hits"]["alarm"] == 1

    bad_status, bad_body = post_preview(
        "/api/analyze",
        {"folder": str(tmp_path), "threshold_mb": 5.0, "size_operator": "invalid"},
    )
    assert bad_status == 400
    assert "大小比较方向无效" in bad_body["error"]


@patch("app.server.sys.platform", "darwin")
@patch("app.server.shutil.which", return_value="/usr/bin/osascript")
@patch("app.server.subprocess.run")
def test_choose_folder_reports_non_cancel_osascript_error(run_mock, _which_mock):
    import pytest

    run_mock.return_value = subprocess.CompletedProcess(
        args=[],
        returncode=1,
        stdout="",
        stderr="execution error: Not authorized to send Apple events (-1743)",
    )
    with pytest.raises(ValueError, match="无法打开目录选择器"):
        choose_folder()


def test_media_and_file_actions_validate_paths_and_support_range(tmp_path, monkeypatch):
    import pytest
    from urllib.parse import quote

    clip = tmp_path / "2024010100_clip.mp4"
    clip.write_bytes(b"0123456789abcdef")
    txt = tmp_path / "notes.txt"
    txt.write_text("secret", encoding="utf-8")

    # Reject non-video extensions and symlinks
    with pytest.raises(ValueError, match="视频文件"):
        server._validate_video_file(str(txt))

    link = tmp_path / "link.mp4"
    link.symlink_to(clip)
    with pytest.raises(ValueError, match="symlink|无效"):
        server._validate_video_file(str(link))

    alias = tmp_path / "alias.mp4"
    alias.hardlink_to(clip)
    with pytest.raises(ValueError, match="无效"):
        server._validate_video_file(str(alias))
    assert list(server.iter_videos(tmp_path)) == []
    alias.unlink()

    monkeypatch.setattr(server, "ANALYZE_JOBS", {"test": {
        "job_id": "test", "folder": str(tmp_path), "control": "run", "started_at": time.monotonic(),
    }})
    server.run_analyze_job("test", tmp_path, 1.0, True, False, 2.0)
    media_id = server.get_analyze_job("test")["result"]["entries"][0]["media_id"]

    def get_media(query):
        handler = object.__new__(server.AppHandler)
        handler.path = "/api/media?" + query
        handler.headers = {"Range": "bytes=4-9"}
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.do_GET()
        return handler.send_response.call_args.args[0], handler.wfile.getvalue()

    assert get_media(f"path={quote(str(clip))}")[0] == 400
    assert get_media(f"media_id={media_id}") == (206, b"456789")
    with patch("app.server.sys.platform", "darwin"), patch(
        "app.server.shutil.which", return_value="/usr/bin/open"
    ), patch("app.server.subprocess.run") as run_mock:
        for route in ("/api/reveal-file", "/api/open-file"):
            assert post_preview(route, {"path": str(clip)})[0] == 400
        run_mock.assert_not_called()
        status, res = post_preview("/api/reveal-file", {"media_id": media_id})
        assert status == 200 and res["revealed"] == str(clip.resolve())
        assert run_mock.call_args.args[0][:2] == ["open", "-R"]
        status, res = post_preview("/api/open-file", {"media_id": media_id})
        assert status == 200 and res["opened"] == str(clip.resolve())
        assert run_mock.call_args.args[0][:1] == ["open"]

    clip.write_bytes(b"changed")
    assert get_media(f"media_id={media_id}")[0] == 400
    server.ANALYZE_JOBS.clear()
    with pytest.raises(ValueError, match="过期"):
        server._scanned_video(media_id)


def test_truncated_results_retain_matches_and_full_totals(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "MAX_RESPONSE_ENTRIES", 1)
    (tmp_path / "alarm.mp4").write_bytes(b"protected")
    (tmp_path / "b.mp4").write_bytes(b"match")
    (tmp_path / "c.mp4").write_bytes(b"match")
    result = analyze_folder(tmp_path, threshold_mb=1)
    assert result["entries_truncated"]
    assert len(result["entries"]) == len(result["matches"]) == 1
    assert result["entries"][0]["is_protected"] and result["matches"][0]["is_match"]
    assert result["summary"]["match_count"] == 2
    assert result["summary"]["video_count"] == 3


def test_rejects_cross_site_requests():
    handler = object.__new__(server.AppHandler)
    handler.server = Mock(server_port=8765)
    handler.send_error = Mock()
    with patch("http.server.BaseHTTPRequestHandler.parse_request", return_value=True):
        handler.headers = {"Host": "127.0.0.1:8765", "Origin": "http://localhost:9999"}
        assert not handler.parse_request()
        handler.headers = {"Host": "unexpected.invalid:8765"}
        assert not handler.parse_request()
        handler.headers = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}
        assert handler.parse_request()


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
def test_playlist_disguised_as_video_is_protected(tmp_path):
    path = tmp_path / "playlist.mp4"
    path.write_text("ffconcat version 1.0\nfile other.mp4\n")
    result = analyze_folder(tmp_path, threshold_mb=1, use_static_filter=True)
    assert result["entries"][0]["is_protected"]
    assert result["matches"] == []
