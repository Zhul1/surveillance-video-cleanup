#!/usr/bin/env python3
"""Read-only V2.1 second-stage analysis for the 10,000-video pilot.

The program has no move or delete operation.  It reads the first-stage CSV,
validates every video against the two authorized NAS roots, computes content
signals, applies the 30-day and event-protection rules, then writes local audit
artifacts and a thumbnail gallery.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import hashlib
import html
import importlib.util
import json
import math
from surveillance.analysis.intervals import merged_intervals
from surveillance.index.store import IndexStore, VideoSnapshot, compute_partial_digest
import re
import statistics
import subprocess
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

from surveillance.safety.paths import (
    local_file, local_path, new_output_dir, open_output, source_file, write_jpeg, write_text,
)
from surveillance.safety.policy import PROTECTED_KEYWORDS


MODEL_SHA256 = "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f"
SHANGHAI = ZoneInfo("Asia/Shanghai")
AUTHORIZED_ROOTS = (
    Path("/Volumes/Videos/监控视频"),
    Path("/Volumes/TV_Shows/监控视频"),
)
ROOM_ROOTS = {
    "living": Path("/Volumes/Videos/监控视频/客厅"),
    "bedroom": Path("/Volumes/TV_Shows/监控视频/卧室"),
}
TIMESTAMP_RE = re.compile(r"_(\d{10})(?:\D|$)")
DATE_RE = re.compile(r"(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)[-_]?(?:[ T]?([0-2]\d)[-_:]?([0-5]\d)[-_:]?([0-5]\d))?")
AUDIT_FIELDS = [
    "eligible", "source_sha256", "model_sha256", "manual_keep",
    "coverage_complete", "coverage_start", "coverage_end", "coverage_issue",
    "stage1_frames_read", "stage1_samples", "stage2_samples", "deep_person_samples",
    "deep_person_threshold", "prior_protected",
    "scope",
    "local_path",
    "start_time",
    "end_time",
    "age_days",
    "stage1_decision",
    "stage1_motion_avg",
    "stage1_motion_max",
    "stage2_status",
    "frames_read",
    "motion_avg",
    "motion_max",
    "ssim_avg",
    "ssim_min",
    "blur_median",
    "brightness_mean",
    "brightness_range",
    "black_frame_fraction",
    "white_frame_fraction",
    "edge_density",
    "entropy_mean",
    "low_contrast_range",
    "vertical_edge_ratio",
    "person_frame_hits",
    "face_frame_hits",
    "person_max_height_ratio",
    "deep_person_full_frame_hits",
    "deep_person_crop_frame_hits",
    "deep_person_max_confidence",
    "deep_person_detected",
    "child_probability",
    "child_detected",
    "child_activity",
    "family_arrival_signal",
    "alarm_signal",
    "protected_keyword_signal",
    "recent_30d_protected",
    "privacy_occlusion_score",
    "privacy_occlusion_likely",
    "cluster_id",
    "cluster_size",
    "cluster_position",
    "event_buffer_protected",
    "permanent_protected",
    "star_rating",
    "decision",
    "reasons",
    "candidate_confidence",
    "size_bytes",
    "error",
]


def is_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_video_path(scope: str, value: str, *, require_exists: bool = True) -> Path:
    if scope not in ROOM_ROOTS:
        raise ValueError(f"unknown scope: {scope!r}")
    path = Path(value)
    root = ROOM_ROOTS[scope]
    if (not path.is_absolute() or not path.is_relative_to(root)
            or {"..", "#recycle", "@eadir"}.intersection(part.casefold() for part in path.parts)
            or not any(root.is_relative_to(base) for base in AUTHORIZED_ROOTS)):
        raise ValueError("outside authorized camera scope")
    if require_exists:
        source_file(path)
    resolved_path = path.resolve(strict=require_exists)
    if resolved_path != path or (require_exists and not path.is_file()):
        raise ValueError("video must be a regular file without symlinks")
    return resolved_path


def validate_output_dir(path: Path) -> Path:
    resolved = local_path(path)
    for root in AUTHORIZED_ROOTS:
        if is_under(resolved, root):
            raise ValueError(f"output directory must be local, not on NAS: {resolved}")
    return resolved


def parse_as_of(value: str | None) -> dt.datetime:
    if not value:
        return dt.datetime.now(tz=SHANGHAI)
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    return parsed.astimezone(SHANGHAI)


def video_start(path: Path) -> dt.datetime | None:
    try:
        match = TIMESTAMP_RE.search(path.name)
        if match:
            return dt.datetime.fromtimestamp(int(match.group(1)), tz=SHANGHAI)
        match = DATE_RE.search(path.name)
        if match and all(match.groups()):
            return dt.datetime(*(int(part) for part in match.groups()), tzinfo=SHANGHAI)
    except (ValueError, OSError, OverflowError):
        pass
    return None


def safe_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def sample_frames(path: str, count: int):
    from surveillance.video.video_io import sample_frames as sample_frames_from_io

    return sample_frames_from_io(path, count, max_width=360, clamp=None, strict=True)


def global_ssim(before, after) -> float:
    import numpy as np

    x = before.astype(np.float64)
    y = after.astype(np.float64)
    mu_x = float(x.mean())
    mu_y = float(y.mean())
    var_x = float(x.var())
    var_y = float(y.var())
    covariance = float(((x - mu_x) * (y - mu_y)).mean())
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    numerator = (2 * mu_x * mu_y + c1) * (2 * covariance + c2)
    denominator = (mu_x * mu_x + mu_y * mu_y + c1) * (var_x + var_y + c2)
    return max(-1.0, min(1.0, numerator / denominator if denominator else 1.0))


def frame_entropy(gray) -> float:
    import cv2
    import numpy as np

    hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).reshape(-1)
    probabilities = hist / max(1.0, float(hist.sum()))
    nonzero = probabilities[probabilities > 0]
    return float(-(nonzero * np.log2(nonzero)).sum())


_DETECTOR_CACHE = None


def _detectors():
    import cv2

    global _DETECTOR_CACHE
    if _DETECTOR_CACHE is not None:
        return _DETECTOR_CACHE
    face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    profile = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
    upper = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_upperbody.xml")
    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    _DETECTOR_CACHE = (face, profile, upper, hog)
    return _DETECTOR_CACHE


def analyze_content(path: str, sample_count: int, *, full_person_detection: bool) -> dict[str, object]:
    import cv2
    import numpy as np

    frames, duration = sample_frames(path, sample_count)
    if len(frames) != sample_count:
        raise RuntimeError(f"too few readable frames: {len(frames)}/{sample_count}")
    face_detector, profile_detector, upper_detector, hog = _detectors()
    grays = []
    blurs = []
    brightness = []
    black_flags = []
    white_flags = []
    edge_densities = []
    entropies = []
    contrast_ranges = []
    vertical_ratios = []
    person_flags = []
    face_flags = []
    body_height_ratios: list[float] = []

    for frame in frames:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        equalized = cv2.equalizeHist(gray)
        grays.append(cv2.GaussianBlur(gray, (5, 5), 0))
        blurs.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
        brightness.append(float(gray.mean()))
        black_flags.append(float(np.mean(gray <= 18)) >= 0.92)
        white_flags.append(float(np.mean(gray >= 238)) >= 0.92)
        edges = cv2.Canny(gray, 50, 140)
        edge_densities.append(float(np.mean(edges > 0)))
        entropies.append(frame_entropy(gray))
        p5, p95 = np.percentile(gray, [5, 95])
        contrast_ranges.append(float(p95 - p5))
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        strong = (np.abs(gx) + np.abs(gy)) > 40
        vertical = (np.abs(gx) > np.abs(gy) * 1.35) & strong
        vertical_ratios.append(float(vertical.sum() / max(1, strong.sum())))

        faces = face_detector.detectMultiScale(equalized, 1.08, 4, minSize=(20, 20))
        profiles = profile_detector.detectMultiScale(equalized, 1.08, 4, minSize=(20, 20))
        uppers = upper_detector.detectMultiScale(equalized, 1.08, 4, minSize=(28, 28))
        confident_hog = []
        if full_person_detection:
            if frame.shape[0] < 128 or frame.shape[1] < 64:
                raise RuntimeError("frame too small for HOG")
            hog_rects, hog_weights = hog.detectMultiScale(
                frame,
                winStride=(8, 8),
                padding=(8, 8),
                scale=1.06,
            )
            confident_hog = [
                rect
                for rect, weight in zip(hog_rects, np.asarray(hog_weights).reshape(-1))
                if float(weight) >= 0.35
            ]
        for _x, _y, _w, height in [*confident_hog, *uppers]:
            body_height_ratios.append(float(height / max(1, frame.shape[0])))
        face_hit = bool(len(faces) or len(profiles))
        person_hit = bool(face_hit or confident_hog or len(uppers))
        face_flags.append(face_hit)
        person_flags.append(person_hit)

    motion_scores = [
        float(np.mean(cv2.absdiff(before, after) > 18))
        for before, after in zip(grays, grays[1:])
    ]
    ssim_scores = [global_ssim(before, after) for before, after in zip(grays, grays[1:])]
    person_hits = sum(person_flags)
    face_hits = sum(face_flags)
    max_height_ratio = max(body_height_ratios, default=0.0)

    child_probability = 0.0
    if person_hits:
        child_probability = 0.35
        if body_height_ratios and statistics.median(body_height_ratios) <= 0.58:
            child_probability += 0.25
        if face_hits and max_height_ratio and max_height_ratio <= 0.62:
            child_probability += 0.15
        if person_hits >= 2:
            child_probability += 0.05
    child_probability = min(0.85, child_probability)

    return {
        "duration": duration,
        "frames_read": len(frames),
        "motion_avg": statistics.fmean(motion_scores) if motion_scores else 0.0,
        "motion_max": max(motion_scores, default=0.0),
        "ssim_avg": statistics.fmean(ssim_scores) if ssim_scores else 1.0,
        "ssim_min": min(ssim_scores, default=1.0),
        "blur_median": statistics.median(blurs),
        "brightness_mean": statistics.fmean(brightness),
        "brightness_range": max(brightness) - min(brightness),
        "black_frame_fraction": statistics.fmean(black_flags),
        "white_frame_fraction": statistics.fmean(white_flags),
        "edge_density": statistics.fmean(edge_densities),
        "entropy_mean": statistics.fmean(entropies),
        "low_contrast_range": statistics.median(contrast_ranges),
        "vertical_edge_ratio": statistics.fmean(vertical_ratios),
        "person_frame_hits": person_hits,
        "face_frame_hits": face_hits,
        "person_max_height_ratio": max_height_ratio,
        "child_probability": child_probability,
        "person_flags": person_flags,
    }


def privacy_score(scope: str, metrics: dict[str, object]) -> float:
    if scope != "bedroom":
        return 0.0
    score = 0.0
    if safe_float(metrics.get("ssim_avg")) >= 0.992:
        score += 0.25
    elif safe_float(metrics.get("ssim_avg")) >= 0.982:
        score += 0.15
    if safe_float(metrics.get("motion_avg")) <= 0.001:
        score += 0.20
    if safe_float(metrics.get("brightness_range")) <= 8:
        score += 0.10
    if safe_float(metrics.get("edge_density")) <= 0.035:
        score += 0.12
    if safe_float(metrics.get("low_contrast_range")) <= 42:
        score += 0.10
    if safe_float(metrics.get("blur_median")) <= 55:
        score += 0.08
    if safe_float(metrics.get("vertical_edge_ratio")) >= 0.62:
        score += 0.10
    if max(
        safe_float(metrics.get("black_frame_fraction")),
        safe_float(metrics.get("white_frame_fraction")),
    ) >= 0.75:
        score += 0.18
    return min(1.0, score)


def base_result(row: dict[str, str], as_of: dt.datetime, metrics: dict[str, object] | None, error: str = "") -> dict[str, object]:
    path = Path(row["local_path"])
    start = video_start(path)
    duration = safe_float((metrics or {}).get("duration"))
    end = start + dt.timedelta(seconds=duration) if start and 0 < duration <= 86400 else None
    age_days = (as_of - end).total_seconds() / 86400 if end else math.inf
    path_lower = str(path).lower()
    protected_keyword = any(keyword in path_lower for keyword in PROTECTED_KEYWORDS)
    alarm_signal = any(keyword in path_lower for keyword in ("alarm", "alert", "报警", "警报", "告警", "sos"))
    recent = bool(end and end >= as_of - dt.timedelta(days=30))
    values = metrics or {}
    person_hits = int(values.get("person_frame_hits", 0) or 0)
    child_probability = safe_float(values.get("child_probability"))
    child_detected = child_probability >= 0.65
    motion_avg = safe_float(values.get("motion_avg"), safe_float(row.get("motion_avg")))
    motion_max = safe_float(values.get("motion_max"), safe_float(row.get("motion_max")))
    child_activity = child_detected and (motion_avg >= 0.005 or motion_max >= 0.012)
    flags = list(values.get("person_flags", []) or [])
    family_arrival = bool(
        row["scope"] == "living"
        and len(flags) >= 3
        and not flags[0]
        and any(flags[len(flags) // 2 :])
        and motion_max >= 0.01
    )
    pscore = privacy_score(row["scope"], values)
    privacy_likely = pscore >= 0.72 and person_hits == 0

    reasons: list[str] = []
    permanent = False
    confidence = 0.0
    manual_keep = str(row.get("manual_keep", "false")).lower() != "false"
    prior = bool(row.get("_prior"))
    if manual_keep or prior:
        permanent = True
        reasons.append("manual_keep" if manual_keep else "prior_protected")
    if metrics is not None:
        if not end or start.year < 2000 or end > as_of or duration > 180:
            permanent = True
            reasons.append("invalid_time_or_long_clip")
        if (int(values.get("frames_read", 0)) != int(row.get("_samples", 8))
                or (row.get("frames_read") is not None and
                    safe_float(row["frames_read"]) != safe_float(row.get("samples"), 3))):
            permanent = True
            reasons.append("incomplete_sampling")
    if recent:
        permanent = True
        reasons.append("recent_30d")
    if alarm_signal:
        permanent = True
        reasons.append("alarm")
    elif protected_keyword:
        permanent = True
        reasons.append("protected_keyword")
    if child_detected:
        permanent = True
        reasons.append("child_detected_conservative")
    if child_activity:
        permanent = True
        reasons.append("child_activity")
    if family_arrival:
        permanent = True
        reasons.append("family_arrival_signal")
    if (person_hits or values.get("face_frame_hits") or any(flags) or child_probability > 0) and not child_detected:
        permanent = True
        reasons.append("person_present_child_not_excluded")

    if permanent:
        stars = 1
        decision = "permanent_protect"
    elif error or row.get("error") or metrics is None or row["decision"] not in ("low_motion_candidate", "activity_retained"):
        stars = 1
        decision = "keep_uncertain"
        reasons.append("unreadable_or_analysis_error")
    elif row["decision"] == "activity_retained" or motion_avg >= 0.008 or motion_max >= 0.02:
        stars = 2
        decision = "keep_activity"
        reasons.append("meaningful_motion")
    else:
        sufficiently_sampled = int(values.get("frames_read", 0) or 0) >= 6
        no_person = person_hits == 0
        near_static = safe_float(values.get("ssim_avg")) >= 0.985 and motion_avg <= 0.002
        very_static = safe_float(values.get("ssim_avg")) >= 0.995 and motion_avg <= 0.0007
        lighting_stable = safe_float(values.get("brightness_range"), 999.0) <= 12
        no_screen_anomaly = max(
            safe_float(values.get("black_frame_fraction")),
            safe_float(values.get("white_frame_fraction")),
        ) < 0.75
        if sufficiently_sampled and no_person and privacy_likely and near_static:
            stars = 5
            decision = "five_star_candidate"
            confidence = min(0.99, 0.78 + 0.20 * pscore)
            reasons.extend(["bedroom_privacy_occlusion_likely", "no_person", "near_static"])
        elif sufficiently_sampled and no_person and very_static and lighting_stable and no_screen_anomaly:
            stars = 5
            decision = "five_star_candidate"
            confidence = 0.94
            reasons.extend(["no_person", "very_static", "lighting_stable"])
        elif sufficiently_sampled and no_person and near_static:
            stars = 4
            decision = "review_candidate"
            confidence = 0.78
            reasons.extend(["no_person", "near_static", "needs_review"])
        else:
            stars = 3
            decision = "keep_for_reassessment"
            reasons.append("insufficient_delete_evidence")

    result: dict[str, object] = {
        "scope": row["scope"],
        "manual_keep": manual_keep,
        "prior_protected": prior,
        "eligible": False,
        "coverage_complete": False,
        "stage1_frames_read": row.get("frames_read", ""),
        "stage1_samples": row.get("samples", 3),
        "stage2_samples": row.get("_samples", 8),
        "local_path": str(path),
        "_start": start,
        "_end": end,
        "start_time": start.isoformat() if start else "",
        "end_time": end.isoformat() if end else "",
        "age_days": round(age_days, 3) if math.isfinite(age_days) else "",
        "stage1_decision": row["decision"],
        "stage1_motion_avg": row.get("motion_avg", ""),
        "stage1_motion_max": row.get("motion_max", ""),
        "stage2_status": "analyzed" if metrics is not None and not error else "error_keep",
        "frames_read": int(values.get("frames_read", 0) or 0),
        "motion_avg": round(motion_avg, 7),
        "motion_max": round(motion_max, 7),
        "ssim_avg": round(safe_float(values.get("ssim_avg")), 7) if metrics else "",
        "ssim_min": round(safe_float(values.get("ssim_min")), 7) if metrics else "",
        "blur_median": round(safe_float(values.get("blur_median")), 3) if metrics else "",
        "brightness_mean": round(safe_float(values.get("brightness_mean")), 3) if metrics else "",
        "brightness_range": round(safe_float(values.get("brightness_range")), 3) if metrics else "",
        "black_frame_fraction": round(safe_float(values.get("black_frame_fraction")), 4) if metrics else "",
        "white_frame_fraction": round(safe_float(values.get("white_frame_fraction")), 4) if metrics else "",
        "edge_density": round(safe_float(values.get("edge_density")), 6) if metrics else "",
        "entropy_mean": round(safe_float(values.get("entropy_mean")), 4) if metrics else "",
        "low_contrast_range": round(safe_float(values.get("low_contrast_range")), 3) if metrics else "",
        "vertical_edge_ratio": round(safe_float(values.get("vertical_edge_ratio")), 4) if metrics else "",
        "person_frame_hits": person_hits,
        "face_frame_hits": int(values.get("face_frame_hits", 0) or 0),
        "person_max_height_ratio": round(safe_float(values.get("person_max_height_ratio")), 4),
        "child_probability": round(child_probability, 3),
        "child_detected": child_detected,
        "child_activity": child_activity,
        "family_arrival_signal": family_arrival,
        "alarm_signal": alarm_signal,
        "protected_keyword_signal": protected_keyword,
        "recent_30d_protected": recent,
        "privacy_occlusion_score": round(pscore, 3),
        "privacy_occlusion_likely": privacy_likely,
        "cluster_id": "",
        "cluster_size": 1,
        "cluster_position": "single",
        "event_buffer_protected": False,
        "permanent_protected": permanent,
        "star_rating": stars,
        "decision": decision,
        "reasons": reasons,
        "candidate_confidence": round(confidence, 3),
        "size_bytes": int(row.get("size_bytes") or 0),
        "error": error or row.get("error", ""),
    }
    return result


def protected_duration(path: Path) -> int | None:
    """Bound a failed clip for exclusion only. Never supply usable coverage."""
    if path.suffix.lower() != ".mp4" or not 0 < path.stat().st_size <= 128 * 1024**2:
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
             "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2", "-select_streams", "v:0",
             "-read_intervals", "%+#21601",
             "-show_entries", "format=duration:stream=duration,start_time,nb_frames:packet=pts_time,duration_time",
             "-of", "json", str(path)],
            capture_output=True, timeout=30, check=True,
        )
        if result.stderr:
            return None
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        packets = data["packets"]
        # Cap ffprobe output even for an MP4 containing many tiny packets.
        if not 0 < len(packets) == int(stream["nb_frames"]) <= 21600:
            return None
        start = float(stream["start_time"])
        spans = [(float(p["pts_time"]), float(p["duration_time"])) for p in packets]
        if not abs(start) <= 0.1 or not all(
            -0.1 <= pts < 180 and 0 < length <= 180 and pts + length <= 180
            for pts, length in spans
        ):
            return None
        if abs(min(pts for pts, _ in spans) - start) > 0.1:
            return None
        times = [max(pts + length for pts, length in spans),
                 float(stream["duration"]), float(data["format"]["duration"])]
        if all(0 < t <= 180 for t in times) and max(times) - min(times) <= 0.25:
            return math.ceil(max(times)) + 1
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, subprocess.SubprocessError):
        pass
    return None


def bound_errors(results):
    """Only known starts and independently verified durations can localize an error."""
    for row in results:
        if not row["error"] or not row["_start"]:
            continue
        path = validate_video_path(row["scope"], row["local_path"])
        before = file_identity(path.stat())
        if row.get("_identity", before) != before:
            raise ValueError("source changed before duration check")
        seconds = protected_duration(path)
        if before != file_identity(path.stat()):
            raise ValueError("source changed during duration check")
        row["_identity"] = before
        if seconds:
            until = row["_start"] + dt.timedelta(seconds=seconds)
            # A model failure can leave an independently measured video duration.
            row["_protected_until"] = max(until, row["_end"] or until)
            row["reasons"].append("verified_error_exclusion")


def apply_event_buffers(results: list[dict[str, object]], minutes: int = 5) -> None:
    """One camera per scope. Index all supplied batches before exporting any."""
    if minutes < 5:
        raise ValueError("event protection requires at least five minutes")
    window = dt.timedelta(minutes=minutes)
    groups = defaultdict(list)
    for row in results:
        groups[row["scope"]].append(row)
    for rows in groups.values():
        intervals, events = [], []
        unknown_time = False
        uncertain_from = None
        for row in rows:
            start, end = row["_start"], row["_end"]
            if start and row["error"] and row.get("_protected_until", start) > start:
                events.append((start - window, row["_protected_until"] + window))
                continue
            if start and row["error"]:
                # Nothing following an unbounded clip is independently verifiable.
                boundary = start - window
                uncertain_from = min(uncertain_from or boundary, boundary)
                continue
            if not start or not end:
                unknown_time = True
                continue
            if row["permanent_protected"] or row["decision"] == "keep_uncertain":
                events.append((start - window, end + window))
            if "invalid_time_or_long_clip" not in row["reasons"]:
                intervals.append((start, end))
        starts, ends = merged_intervals(intervals)
        event_starts, event_ends = merged_intervals(events)
        for row in rows:
            start, end = row["_start"], row["_end"]
            row.update(coverage_complete=False, coverage_issue="unknown_time")
            if row["error"]:
                row.update(coverage_issue="analysis_error")
                continue
            if not start or not end:
                continue
            i = bisect.bisect_right(starts, start) - 1
            if i >= 0 and ends[i] >= end:
                row.update(coverage_start=starts[i].isoformat(), coverage_end=ends[i].isoformat())
                if not unknown_time and uncertain_from is not None and end >= uncertain_from:
                    row.update(coverage_issue="unbounded_error")
                elif not unknown_time:
                    complete = starts[i] <= start - window and ends[i] >= end + window
                    row.update(coverage_complete=complete, coverage_issue="" if complete else "timeline_gap")
            j = bisect.bisect_right(event_starts, end) - 1
            if j >= 0 and event_ends[j] >= start and not row["permanent_protected"]:
                row.update(event_buffer_protected=True, permanent_protected=True,
                           star_rating=1, decision="permanent_protect", candidate_confidence=0.0)
                row["reasons"].append("event_5m_buffer")


def apply_time_clusters(results: list[dict[str, object]], max_gap_seconds: int = 120) -> None:
    by_scope: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in results:
        if row["_start"] and row["_end"]:
            by_scope[str(row["scope"])].append(row)
    for scope, rows in by_scope.items():
        rows.sort(key=lambda item: item["_start"])
        clusters: list[list[dict[str, object]]] = []
        current: list[dict[str, object]] = []
        for row in rows:
            if current and (row["star_rating"] != 5 or
                            (row["_start"] - current[-1]["_end"]).total_seconds() > max_gap_seconds):
                clusters.append(current)
                current = []
            if row["star_rating"] == 5:
                current.append(row)
            else:
                clusters.append([row])
        if current:
            clusters.append(current)
        for index, cluster in enumerate(clusters, start=1):
            cluster_id = f"{scope}-{index:05d}"
            for position, row in enumerate(cluster):
                row["cluster_id"] = cluster_id
                row["cluster_size"] = len(cluster)
                row["cluster_position"] = (
                    "single"
                    if len(cluster) == 1
                    else "first"
                    if position == 0
                    else "last"
                    if position == len(cluster) - 1
                    else "middle"
                )
            candidates = [row for row in cluster if row["star_rating"] == 5]
            if len(cluster) >= 3 and len(candidates) == len(cluster):
                for anchor in (cluster[0], cluster[-1]):
                    anchor["star_rating"] = 3
                    anchor["decision"] = "keep_cluster_anchor"
                    anchor["candidate_confidence"] = 0.0
                    anchor["reasons"].append("continuous_cluster_anchor")
            elif len(cluster) == 2 and len(candidates) == 2:
                for row in cluster:
                    row["star_rating"] = 4
                    row["decision"] = "review_candidate"
                    row["candidate_confidence"] = min(safe_float(row["candidate_confidence"]), 0.8)
                    row["reasons"].append("two_clip_cluster_needs_review")


def file_identity(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def analyze_worker(row: dict[str, str], as_of_iso: str, low_motion_samples: int, activity_samples: int) -> dict[str, object]:
    as_of = parse_as_of(as_of_iso)
    path: Path | None = None
    try:
        path = validate_video_path(row["scope"], row["local_path"], require_exists=True)
        samples = low_motion_samples if row["decision"] == "low_motion_candidate" else activity_samples
        before = path.stat()
        row = dict(row, _samples=samples)
        if before.st_size != int(row["size_bytes"]) or before.st_size <= 0:
            raise RuntimeError("source size changed or empty")
        if int(row["frames_read"]) != int(row.get("samples", 3)) or int(row["frames_read"]) < 3:
            raise RuntimeError("incomplete stage1 sampling")
        metrics = analyze_content(
            str(path),
            samples,
            full_person_detection=True,
        )
        if not abs(safe_float(row.get("duration")) - metrics["duration"]) <= 0.001:
            raise RuntimeError("source duration changed or unknown")
        result = base_result(row, as_of, metrics)
        result["_metrics"] = metrics
        result["_identity"] = file_identity(before)
        if file_identity(path.stat()) != result["_identity"]:
            raise RuntimeError("source changed during analysis")
        return result
    except Exception as exc:
        fallback_row = dict(row)
        if path is not None:
            try:
                fallback_row["size_bytes"] = str(path.stat().st_size)
            except OSError:
                pass
        return base_result(fallback_row, as_of, None, repr(exc))


_MP_DETECTOR_CACHE: dict[tuple[str, float], object] = {}


def _deep_person_detector(model_path: str, threshold: float):
    key = (model_path, threshold)
    if key in _MP_DETECTOR_CACHE:
        return _MP_DETECTOR_CACHE[key]
    wrapper = Path(__file__).resolve().parents[2] / "vision" / "mp_persondet.py"
    if not wrapper.is_file():
        raise RuntimeError(f"missing OpenCV PersonDet wrapper: {wrapper}")
    spec = importlib.util.spec_from_file_location("v21_mp_persondet", wrapper)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load PersonDet wrapper: {wrapper}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if file_digest(local_file(Path(model_path))) != MODEL_SHA256:
        raise ValueError("PersonDet checksum mismatch in worker")
    detector = module.MPPersonDet(model_path, scoreThreshold=threshold, topK=50)
    _MP_DETECTOR_CACHE[key] = detector
    return detector


def sample_original_frames(path: str, count: int):
    from surveillance.video.video_io import sample_frames as sample_frames_from_io

    frames, _duration = sample_frames_from_io(path, count, max_width=None, clamp=None, strict=True)
    if len(frames) != count:
        raise RuntimeError(f"too few frames for deep person check: {len(frames)}/{count}")
    return frames


def deep_person_worker(row: dict[str, object], model_path: str, samples: int, threshold: float) -> dict[str, object]:
    try:
        path = validate_video_path(str(row["scope"]), str(row["local_path"]), require_exists=True)
        detector = _deep_person_detector(model_path, threshold)
        frames = sample_original_frames(str(path), samples)
        full_frame_hits = 0
        crop_frame_hits = 0
        max_confidence = 0.0
        for frame in frames:
            full = detector.infer(frame)
            if len(full):
                full_frame_hits += 1
                max_confidence = max(max_confidence, max(float(value[-1]) for value in full))
                # One confident full-frame hit is enough to protect.  It also
                # avoids unnecessary crop inference for obvious people.
                break
            height, width = frame.shape[:2]
            regions = (
                frame[: int(height * 0.72), : int(width * 0.72)],
                frame[: int(height * 0.72), int(width * 0.28) :],
                frame[int(height * 0.28) :, : int(width * 0.72)],
                frame[int(height * 0.28) :, int(width * 0.28) :],
            )
            crop_hit = False
            for region in regions:
                detections = detector.infer(region)
                if len(detections):
                    crop_hit = True
                    max_confidence = max(max_confidence, max(float(value[-1]) for value in detections))
            if crop_hit:
                crop_frame_hits += 1
                break
        detected = full_frame_hits >= 1 or crop_frame_hits >= 1
        return {
            "local_path": str(path),
            "deep_person_full_frame_hits": full_frame_hits,
            "deep_person_crop_frame_hits": crop_frame_hits,
            "deep_person_max_confidence": round(max_confidence, 4),
            "deep_person_detected": detected,
            "error": "",
        }
    except Exception as exc:
        return {
            "local_path": str(row["local_path"]),
            "deep_person_full_frame_hits": 0,
            "deep_person_crop_frame_hits": 0,
            "deep_person_max_confidence": 0.0,
            "deep_person_detected": False,
            "error": repr(exc),
        }


def apply_deep_person_result(row: dict[str, object], deep: dict[str, object]) -> None:
    row["deep_person_full_frame_hits"] = int(deep["deep_person_full_frame_hits"])
    row["deep_person_crop_frame_hits"] = int(deep["deep_person_crop_frame_hits"])
    row["deep_person_max_confidence"] = safe_float(deep["deep_person_max_confidence"])
    row["deep_person_detected"] = bool(deep["deep_person_detected"] or row["deep_person_full_frame_hits"] or row["deep_person_crop_frame_hits"])
    deep_error = str(deep.get("error") or "")
    if deep_error:
        row["permanent_protected"] = True
        row["star_rating"] = 3
        row["decision"] = "keep_uncertain"
        row["candidate_confidence"] = 0.0
        row["stage2_status"] = "deep_person_error_keep"
        row["error"] = " | ".join(value for value in (str(row.get("error") or ""), deep_error) if value)
        if "deep_person_check_error" not in row["reasons"]:
            row["reasons"].append("deep_person_check_error")
    elif row["deep_person_detected"]:
        row["child_probability"] = max(0.65, safe_float(row.get("child_probability")))
        row["child_detected"] = True
        row["permanent_protected"] = True
        row["star_rating"] = 1
        row["decision"] = "permanent_protect"
        row["candidate_confidence"] = 0.0
        row["stage2_status"] = "analyzed_deep_person_protect"
        if "deep_person_detected_child_not_excluded" not in row["reasons"]:
            row["reasons"].append("deep_person_detected_child_not_excluded")
    else:
        row["stage2_status"] = "analyzed_deep_person_clear"


def refine_deep_people(
    results: list[dict[str, object]],
    model_path: Path,
    workers: int,
    samples: int,
    threshold: float,
) -> None:
    model = local_file(model_path)
    if file_digest(model) != MODEL_SHA256:
        raise ValueError("unexpected PersonDet model SHA-256")
    candidates = [row for row in results if row["star_rating"] == 5]
    for row in candidates:
        row.update(model_sha256=MODEL_SHA256, deep_person_samples=samples, deep_person_threshold=threshold)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(deep_person_worker, row, str(model), samples, threshold): row
            for row in candidates
        }
        for index, future in enumerate(as_completed(futures), start=1):
            deep = future.result()
            apply_deep_person_result(futures[future], deep)
            if index % 50 == 0 or index == len(futures):
                print(f"deep_person_progress={index}/{len(futures)}", flush=True)
    if file_digest(model) != MODEL_SHA256:
        raise ValueError("PersonDet changed during inference")


def restrict_five_star_to_privacy_occlusion(results: list[dict[str, object]]) -> None:
    """Keep automatic five-star status only for the user's explicit privacy case.

    Static living-room and ordinary bed views can contain distant, sleeping or
    partially covered people that both detectors miss.  They remain review
    candidates, never high-confidence delete candidates.
    """
    for row in results:
        if row["star_rating"] != 5:
            continue
        if row["scope"] == "bedroom" and row["privacy_occlusion_likely"]:
            continue
        row["star_rating"] = 4
        row["decision"] = "review_candidate"
        row["candidate_confidence"] = min(safe_float(row["candidate_confidence"]), 0.75)
        reason = (
            "bedroom_non_privacy_static_requires_review"
            if row["scope"] == "bedroom"
            else "living_static_requires_manual_person_review"
        )
        if reason not in row["reasons"]:
            row["reasons"].append(reason)


def finalize_evidence(results):
    """Do not trust previously exported eligibility or a cached audit rating."""
    for row in results:
        row["eligible"] = False
        if row["star_rating"] != 5:
            continue
        if row["stage2_status"] != "analyzed_deep_person_clear" or row.get("model_sha256") != MODEL_SHA256:
            reason = "missing_model_verification"
        elif not row["coverage_complete"]:
            reason = "insufficient_context"
        elif (row["permanent_protected"] or row["manual_keep"] or row["error"]
              or row["scope"] != "bedroom" or not row["privacy_occlusion_likely"]
              or row["cluster_position"] != "middle"):
            reason = "insufficient_evidence"
        else:
            path = validate_video_path(row["scope"], row["local_path"])
            digest = file_digest(path)
            if file_identity(path.stat()) != row["_identity"]:
                raise ValueError("candidate changed during analysis")
            row.update(source_sha256=digest, eligible=True)
            continue
        row.update(star_rating=4, decision="review_candidate", candidate_confidence=0.0)
        row["reasons"].append(reason)


def prior_input(raw):
    """Convert an audit back to input; preserve positive signals only."""
    flags = ("manual_keep", "prior_protected", "child_detected", "child_activity",
             "family_arrival_signal", "alarm_signal", "protected_keyword_signal",
             "recent_30d_protected", "event_buffer_protected", "permanent_protected",
             "deep_person_detected")
    hits = ("face_frame_hits", "person_frame_hits", "deep_person_full_frame_hits",
            "deep_person_crop_frame_hits", "child_probability")
    prior = (any(raw.get(k, "").lower() == "true" for k in flags)
             or any(safe_float(raw.get(k)) != 0 for k in hits)
             or raw["decision"] in ("permanent_protect", "keep_uncertain", "keep_cluster_anchor"))
    try:
        duration = (dt.datetime.fromisoformat(raw["end_time"])
                    - dt.datetime.fromisoformat(raw["start_time"])).total_seconds()
    except (ValueError, TypeError):
        duration = 0
    return dict(raw, decision=raw["stage1_decision"], duration=duration, _prior=prior,
                frames_read=raw.get("stage1_frames_read") or 0,
                samples=raw.get("stage1_samples") or 3)


def read_inputs(path: Path, expected_count=None, *, audit=False):
    with local_file(path).open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("missing or duplicate columns")
        rows = list(reader)
    if not rows or (expected_count is not None and len(rows) != expected_count):
        raise ValueError(f"unexpected input count: {len(rows)}")
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("malformed input")
        raw_path = row["local_path"]
        if str(Path(raw_path)) != raw_path:
            raise ValueError("non-canonical input path")
        validate_video_path(row["scope"], raw_path)
    if expected_count == 10_000 and Counter(r["scope"] for r in rows) != Counter(living=5000, bedroom=5000):
        raise ValueError("unexpected room split")
    return [prior_input(row) for row in rows] if audit else rows


def analyze_batches(args, as_of):
    primary = read_inputs(args.stage1_csv or args.existing_analysis_csv, args.expected_count,
                          audit=bool(args.existing_analysis_csv))
    rows = primary.copy()
    for path in args.context_csv:
        rows.extend(read_inputs(path, audit=True))
    paths = {row["local_path"] for row in rows}
    if len(paths) != len(rows):
        raise ValueError("duplicate path across analysis batches")
    if args.manual_keep:
        keep = set(local_file(args.manual_keep).read_text(encoding="utf-8").splitlines())
        if not keep or not keep.issubset(paths):
            raise ValueError("manual keep list must match the input batches")
        for row in rows:
            if row["local_path"] in keep:
                row["manual_keep"] = "true"
    index_db = getattr(args, "index_db", None)
    rule_version = getattr(args, "rule_version", "v2.1")
    model_version = MODEL_SHA256 if args.person_model else "none"
    sample_params = (
        f"lm={args.low_motion_samples},act={args.activity_samples},"
        f"dp={args.deep_person_samples},thr={args.deep_person_threshold}"
    )

    store = IndexStore(index_db) if index_db else None
    video_ids: dict[str, str] = {}
    pending_rows = []
    results = []
    try:
        if store is not None:
            for row in rows:
                path = Path(row["local_path"])
                if not path.exists():
                    pending_rows.append(row)
                    continue
                st = path.stat()
                snap = VideoSnapshot(
                    scope=row["scope"],
                    camera=row["scope"],
                    local_path=str(path),
                    size_bytes=st.st_size,
                    mtime_ns=st.st_mtime_ns,
                    ctime_ns=st.st_ctime_ns,
                    dev=st.st_dev,
                    ino=st.st_ino,
                    content_digest=compute_partial_digest(path),
                    duration=safe_float(row.get("duration")) or None,
                )
                plan = store.plan_incremental(
                    snap,
                    rule_version=rule_version,
                    model_version=model_version,
                    sample_params=sample_params,
                )
                video_ids[row["local_path"]] = plan.video_id
                manual = store.get_manual_decision(plan.video_id)
                if manual and manual.get("decision") == "keep":
                    row["manual_keep"] = "true"
                expected_samples = (
                    args.low_motion_samples
                    if row.get("decision") == "low_motion_candidate"
                    else args.activity_samples
                )
                if (
                    plan.action in ("reuse_all", "reuse_features")
                    and plan.cached_features
                    and int(plan.cached_features.get("frames_read", 0)) == expected_samples
                    and abs(safe_float(row.get("duration")) - safe_float(plan.cached_features.get("duration"))) <= 0.001
                    and st.st_size == int(row["size_bytes"])
                    and int(row.get("frames_read", 0)) == int(row.get("samples", 3))
                    and int(row.get("frames_read", 0)) >= 3
                ):
                    reused = base_result(dict(row, _samples=expected_samples), as_of, plan.cached_features)
                    reused["_metrics"] = plan.cached_features
                    reused["_identity"] = file_identity(st)
                    reused["_cache_hit"] = True
                    results.append(reused)
                else:
                    pending_rows.append(row)
        else:
            pending_rows = rows

        if pending_rows:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                futures = [
                    pool.submit(
                        analyze_worker,
                        row,
                        as_of.isoformat(),
                        args.low_motion_samples,
                        args.activity_samples,
                    )
                    for row in pending_rows
                ]
                for index, future in enumerate(as_completed(futures), start=1):
                    results.append(future.result())
                    if index % 100 == 0 or index == len(futures):
                        print(f"progress={index}/{len(futures)}", flush=True)

        results.sort(key=lambda row: (row["scope"], row["start_time"], row["local_path"]))
        if args.person_model:
            refine_deep_people(results, args.person_model, args.workers, args.deep_person_samples,
                               args.deep_person_threshold)
        bound_errors(results)
        for row in results:
            if "_identity" in row:
                path = validate_video_path(row["scope"], row["local_path"])
                if file_identity(path.stat()) != row["_identity"]:
                    raise ValueError("source or context changed during analysis")
        apply_event_buffers(results, args.event_buffer_minutes)
        restrict_five_star_to_privacy_occlusion(results)
        apply_time_clusters(results, args.cluster_gap_seconds)
        selected = {row["local_path"] for row in primary}
        primary_results = [row for row in results if row["local_path"] in selected]
        finalize_evidence(primary_results)
        if store is not None:
            for row in results:
                vid = video_ids.get(str(row["local_path"]))
                raw_metrics = row.pop("_metrics", None)
                if vid and isinstance(raw_metrics, dict):
                    store.save_analysis(
                        vid,
                        rule_version=rule_version,
                        model_version=model_version,
                        sample_params=sample_params,
                        features=raw_metrics,
                        metrics={"privacy_score": row.get("privacy_score", 0.0)},
                        star_rating=int(row["star_rating"]),
                        decision=str(row["decision"]),
                        reasons=list(row["reasons"]),
                    )
        else:
            for row in results:
                row.pop("_metrics", None)
        return primary_results, coverage_sources(results, primary_results, args.event_buffer_minutes)
    finally:
        if store is not None:
            store.close()


def coverage_sources(results, primary, minutes):
    """Retain exact source identities for execution-time checks of eligible windows."""
    window = dt.timedelta(minutes=minutes)
    cameras = defaultdict(list)
    for row in results:
        if row["_start"] and row["_end"] and "_identity" in row:
            cameras[row["scope"]].append(row)
    starts = {key: [row["_start"] for row in rows] for key, rows in cameras.items()}
    evidence = {}
    for row in primary:
        if not row["eligible"]:
            continue
        key = row["scope"]
        left, right = row["_start"] - window, row["_end"] + window
        # Longer clips are protected events, so cannot overlap an eligible window.
        lo = bisect.bisect_left(starts[key], left - dt.timedelta(seconds=180))
        hi = bisect.bisect_right(starts[key], right)
        evidence[row["local_path"]] = {
            item["local_path"]: list(item["_identity"])
            for item in cameras[key][lo:hi] if item["_end"] >= left
        }
    return evidence


def csv_value(field: str, value: object) -> object:
    if field == "reasons":
        return "|".join(value) if isinstance(value, list) else value
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def write_csv(path: Path, rows: Iterable[dict[str, object]]) -> None:
    with open_output(path) as handle:
        writer = csv.DictWriter(handle, fieldnames=AUDIT_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: csv_value(field, row.get(field, "")) for field in AUDIT_FIELDS})


def make_thumbnail(row: dict[str, object], thumbs: Path) -> tuple[str, str]:
    import cv2
    import numpy as np

    source = str(row["local_path"])
    validate_video_path(row["scope"], source)
    frames, _duration = sample_frames(source, 3)
    if not frames:
        raise RuntimeError("no thumbnail frames")
    resized = []
    for frame in frames:
        height, width = frame.shape[:2]
        target_width = 220
        resized.append(cv2.resize(frame, (target_width, max(1, round(height * target_width / width)))))
    height = max(frame.shape[0] for frame in resized)
    padded = [
        cv2.copyMakeBorder(frame, 0, height - frame.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 20))
        for frame in resized
    ]
    strip = cv2.hconcat(padded)
    label = np.full((36, strip.shape[1], 3), 245, dtype=np.uint8)
    cv2.putText(
        label,
        f"5-star {row['scope']} conf={safe_float(row['candidate_confidence']):.2f}",
        (8, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (25, 25, 25),
        1,
        cv2.LINE_AA,
    )
    card = cv2.vconcat([label, strip])
    token = hashlib.sha1(source.encode("utf-8")).hexdigest()[:16] + ".jpg"
    target = thumbs / token
    write_jpeg(target, card, 76)
    return source, token


def write_gallery(out_dir: Path, candidates: list[dict[str, object]], workers: int) -> dict[str, object]:
    gallery = new_output_dir(out_dir / "gallery")
    thumbs = new_output_dir(gallery / "thumbs")
    thumbnail_names: dict[str, str] = {}
    failures: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 6))) as pool:
        futures = {pool.submit(make_thumbnail, row, thumbs): row for row in candidates}
        for future in as_completed(futures):
            row = futures[future]
            try:
                source, token = future.result()
                thumbnail_names[source] = token
            except Exception as exc:
                failures.append({"path": str(row["local_path"]), "error": repr(exc)})

    cards = []
    for row in candidates:
        source = str(row["local_path"])
        token = thumbnail_names.get(source)
        if not token:
            continue
        reasons = ", ".join(row["reasons"])
        cards.append(
            f"""<article class=\"card\" data-room=\"{html.escape(str(row['scope']))}\" data-reason=\"{html.escape(reasons)}\">
<img loading=\"lazy\" src=\"thumbs/{token}\" alt=\"candidate thumbnail\">
<div class=\"body\"><div class=\"badges\"><span>★★★★★</span><span>{html.escape(str(row['scope']))}</span><span>{safe_float(row['candidate_confidence']):.0%}</span></div>
<p class=\"path\">{html.escape(source)}</p><p>{html.escape(reasons)}</p>
<dl><dt>Motion</dt><dd>{safe_float(row['motion_avg']):.6f}</dd><dt>SSIM</dt><dd>{safe_float(row['ssim_avg']):.4f}</dd><dt>Privacy</dt><dd>{safe_float(row['privacy_occlusion_score']):.2f}</dd></dl></div></article>"""
        )
    document = f"""<!doctype html>
<html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">
<title>Surveillance Cleaner V2.1 五星候选画册</title>
<style>
:root{{--bg:#f3f1eb;--card:#fff;--ink:#17201e;--muted:#68716e;--accent:#0d6b57;--warn:#c44d2d}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}
header{{position:sticky;top:0;z-index:2;background:rgba(243,241,235,.95);backdrop-filter:blur(12px);padding:22px max(24px,4vw);border-bottom:1px solid #d9d5cb}}
h1{{margin:0 0 6px;font-size:26px}} header p{{margin:0;color:var(--muted)}} .filters{{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap}}
button{{border:1px solid #c8c3b8;background:#fff;border-radius:999px;padding:7px 14px;cursor:pointer}} button.active{{background:var(--accent);color:#fff;border-color:var(--accent)}}
main{{padding:24px max(24px,4vw);display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:18px}}
.card{{background:var(--card);border:1px solid #dedad1;border-radius:16px;overflow:hidden;box-shadow:0 5px 18px rgba(42,46,44,.06)}} img{{display:block;width:100%;background:#111}}
.body{{padding:14px}} .badges{{display:flex;gap:8px}} .badges span{{background:#edf4f1;color:var(--accent);padding:3px 8px;border-radius:999px;font-size:12px}}
.badges span:first-child{{background:#fff0ea;color:var(--warn)}} .path{{font-family:ui-monospace,SFMono-Regular,monospace;font-size:11px;word-break:break-all;color:var(--muted)}}
dl{{display:grid;grid-template-columns:auto 1fr auto 1fr auto 1fr;gap:4px 8px;margin:0}} dt{{color:var(--muted)}} dd{{margin:0;font-variant-numeric:tabular-nums}} .hidden{{display:none}}
</style></head><body>
<header><h1>五星候选画册 · V2.1</h1><p>共 {len(cards)} 条。仅供本地审计；这些文件尚未移动或删除。</p>
<div class=\"filters\"><button class=\"active\" data-filter=\"all\">全部</button><button data-filter=\"living\">客厅</button><button data-filter=\"bedroom\">卧室</button></div></header>
<main>{''.join(cards)}</main>
<script>document.querySelectorAll('button[data-filter]').forEach(b=>b.onclick=()=>{{document.querySelectorAll('button').forEach(x=>x.classList.remove('active'));b.classList.add('active');const f=b.dataset.filter;document.querySelectorAll('.card').forEach(c=>c.classList.toggle('hidden',f!=='all'&&c.dataset.room!==f));}});</script>
</body></html>"""
    write_text(gallery / "index.html", document)
    write_text(gallery / "thumbnail-errors.json", json.dumps(failures, ensure_ascii=False, indent=2) + "\n")
    return {"requested": len(candidates), "created": len(cards), "failed": len(failures)}


def summary_report(results: list[dict[str, object]], as_of: dt.datetime, elapsed: float, gallery: dict[str, object]) -> dict[str, object]:
    decisions = Counter(str(row["decision"]) for row in results)
    stars = Counter(str(row["star_rating"]) for row in results)
    rooms = Counter(str(row["scope"]) for row in results)
    five_star = [row for row in results if row["star_rating"] == 5]
    protected = [row for row in results if row["permanent_protected"]]
    return {
        "version": "2.1",
        "operation": "read_only_second_stage_analysis",
        "as_of": as_of.isoformat(),
        "authorized_roots": [str(path) for path in AUTHORIZED_ROOTS],
        "input_rows": len(results),
        "incomplete_coverage": sum(not row["coverage_complete"] for row in results),
        "room_counts": dict(rooms),
        "decision_counts": dict(decisions),
        "star_counts": dict(stars),
        "five_star_candidates": len(five_star),
        "five_star_policy": "bedroom_privacy_occlusion_only_after_two_person_detectors",
        "five_star_bytes": sum(int(row["size_bytes"]) for row in five_star),
        "permanent_protected": len(protected),
        "recent_30d_protected": sum(bool(row["recent_30d_protected"]) for row in results),
        "child_detected_conservative": sum(bool(row["child_detected"]) for row in results),
        "child_activity": sum(bool(row["child_activity"]) for row in results),
        "family_arrival_signals": sum(bool(row["family_arrival_signal"]) for row in results),
        "alarm_signals": sum(bool(row["alarm_signal"]) for row in results),
        "deep_person_detected": sum(bool(row.get("deep_person_detected")) for row in results),
        "deep_person_errors_kept": sum("deep_person_check_error" in row["reasons"] for row in results),
        "event_buffer_protected": sum(bool(row["event_buffer_protected"]) for row in results),
        "privacy_occlusion_candidates": sum(bool(row["privacy_occlusion_likely"]) for row in five_star),
        "analysis_errors_kept": sum(bool(row["error"]) for row in results),
        "elapsed_seconds": round(elapsed, 3),
        "gallery": gallery,
        "safety": {
            "nas_files_opened_read_only": True,
            "nas_files_moved": 0,
            "nas_files_deleted": 0,
            "delete_command_available": False,
            "stopped_before_deletion": True,
        },
        "limitations": [
            "Child detection is conservative geometry from person, face and upper-body signals; every detected person is protected because child status cannot be excluded.",
            "Family-arrival signals indicate a living-room person-entry pattern, not identity recognition.",
            "Coverage is computed over submitted camera batches. Unknown intervals block eligibility.",
        ],
    }


def write_markdown(path: Path, report: dict[str, object]) -> None:
    gib = report["five_star_bytes"] / (1024**3)
    content = f"""# Surveillance Cleaner V2.1 · 样本审计报告

- 执行时间基准：{report['as_of']}
- 输入样本：{report['input_rows']:,} 条（客厅 {report['room_counts'].get('living', 0):,}；卧室 {report['room_counts'].get('bedroom', 0):,}）
- 上下文覆盖不完整：{report['incomplete_coverage']:,} 条
- 五星候选：{report['five_star_candidates']:,} 条，理论占用 {gib:.2f} GiB
- 永久保护：{report['permanent_protected']:,} 条
- 最近 30 天保护：{report['recent_30d_protected']:,} 条
- 检测错误并保留：{report['analysis_errors_kept']:,} 条

## V2.1 保护信号

- 保守孩子信号：{report['child_detected_conservative']:,}
- 孩子活动：{report['child_activity']:,}
- 客厅人员进入/家人回家信号：{report['family_arrival_signals']:,}
- 报警信号：{report['alarm_signals']:,}
- OpenCV MediaPipe 二次人物复核命中：{report['deep_person_detected']:,}
- 二次人物复核错误并保留：{report['deep_person_errors_kept']:,}
- 事件前后 5 分钟缓冲保护：{report['event_buffer_protected']:,}

## 五星候选构成

- 自动五星策略：仅保留经过两级人物检测且命中卧室窗帘/遮挡隐私规则的画面；普通客厅静态与床面静态降为四星人工复核。
- 卧室窗帘/遮挡隐私画面信号：{report['privacy_occlusion_candidates']:,}
- 本地画册：{report['gallery']['created']:,} 张缩略图（失败 {report['gallery']['failed']:,}）

## 安全结论

本轮只有读取与本地报告输出。NAS 文件移动 0、删除 0；程序中没有删除命令，已停在执行删除之前。

## 识别边界

1. 孩子信号来自人体、人脸、上半身和相对尺寸的保守融合；无法排除孩子的任何人物画面都会保护。
2. “家人回家”只表示客厅内出现人员进入模式，不做身份识别。
3. 跨批次保护仅覆盖已传入的同一摄像头数据。时间覆盖不完整时禁止五星。
"""
    write_text(path, content)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--stage1-csv", type=Path)
    source.add_argument(
        "--existing-analysis-csv",
        type=Path,
        help="reanalyze an audit from source, retaining existing protection signals",
    )
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, default=10_000)
    parser.add_argument("--as-of", help="ISO-8601; default is current Asia/Shanghai time")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--low-motion-samples", type=int, default=8)
    parser.add_argument("--activity-samples", type=int, default=4)
    parser.add_argument("--event-buffer-minutes", type=int, default=5)
    parser.add_argument("--cluster-gap-seconds", type=int, default=120)
    parser.add_argument("--person-model", type=Path, help="local OpenCV MediaPipe PersonDet ONNX model")
    parser.add_argument("--deep-person-samples", type=int, default=4)
    parser.add_argument("--deep-person-threshold", type=float, default=0.5)
    parser.add_argument("--context-csv", type=Path, action="append", default=[],
                        help="additional audit batch for temporal coverage, repeatable")
    parser.add_argument("--manual-keep", type=Path, help="local list of paths to protect, one per line")
    parser.add_argument("--skip-gallery", action="store_true")
    parser.add_argument("--index-db", type=Path, help="optional local SQLite index for incremental cache")
    parser.add_argument("--rule-version", default="v2.1", help="rule version key for incremental cache")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.expected_count < 1 or args.workers < 1:
        raise SystemExit("expected count and workers must be positive")
    if args.low_motion_samples < 8 or args.activity_samples < 4 or args.deep_person_samples < 4:
        raise SystemExit("minimum sample counts: low-motion 8, activity 4, deep 4")
    if not 0 < args.deep_person_threshold <= 0.5:
        raise SystemExit("deep person threshold must be within (0, 0.5]")
    if args.event_buffer_minutes < 5 or not 0 <= args.cluster_gap_seconds <= 120:
        raise SystemExit("unsafe event buffer or cluster gap")
    as_of = parse_as_of(args.as_of)
    if as_of > dt.datetime.now(SHANGHAI):
        raise SystemExit("future as-of time is forbidden")
    out_dir = new_output_dir(validate_output_dir(args.out_dir))
    started = time.time()
    input_path = args.stage1_csv or args.existing_analysis_csv
    manual_keep = local_file(args.manual_keep) if args.manual_keep else None
    keep_digest = file_digest(manual_keep) if manual_keep else None
    args.context_csv = [local_file(path) for path in args.context_csv]
    context_digests = {str(path): file_digest(path) for path in args.context_csv}
    results, sources = analyze_batches(args, as_of)
    if any(file_digest(local_file(path)) != context_digests[str(path)] for path in args.context_csv):
        raise ValueError("context audit changed during analysis")
    if manual_keep and file_digest(local_file(manual_keep)) != keep_digest:
        raise ValueError("manual keep list changed during analysis")
    candidates = [row for row in results if row["eligible"]]
    write_csv(out_dir / "v21-analysis.csv", results)
    write_csv(out_dir / "five-star-candidates.csv", candidates)
    gallery = {"requested": len(candidates), "created": 0, "failed": 0}
    if not args.skip_gallery:
        gallery = write_gallery(out_dir, candidates, args.workers)
    elapsed = time.time() - started
    report = summary_report(results, as_of, elapsed, gallery)
    write_text(out_dir / "audit-report.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_markdown(out_dir / "report.md", report)
    manifest = {
        "input": str(input_path.resolve()),
        "manual_keep_file": str(manual_keep) if manual_keep else None,
        "manual_keep_sha256": keep_digest,
        "person_model": str(args.person_model.resolve()) if args.person_model else None,
        "person_model_sha256": MODEL_SHA256 if args.person_model else None,
        "audit_sha256": file_digest(out_dir / "v21-analysis.csv"),
        "candidates_sha256": file_digest(out_dir / "five-star-candidates.csv"),
        "context_csv": [str(path) for path in args.context_csv],
        "context_digests": context_digests,
        "coverage_sources": sources,
        "event_buffer_minutes": args.event_buffer_minutes,
        "deep_person_samples": args.deep_person_samples,
        "deep_person_threshold": args.deep_person_threshold,
        "outputs": [
            "v21-analysis.csv",
            "five-star-candidates.csv",
            "audit-report.json",
            "report.md",
            "gallery/index.html" if not args.skip_gallery else None,
        ],
        "safety": report["safety"],
    }
    write_text(out_dir / "run-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
