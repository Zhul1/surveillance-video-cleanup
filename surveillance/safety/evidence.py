"""Validate current operation inputs against a complete local V2.1 run."""
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

from surveillance.analysis import analyze_v21 as rating
from surveillance.safety.paths import local_file, source_file, source_root


def _require(condition, message):
    if not condition:
        raise ValueError(message)


EXPECTED = {
    "eligible": "true", "star_rating": "5", "scope": "bedroom",
    "stage1_decision": "low_motion_candidate", "stage2_status": "analyzed_deep_person_clear",
    "decision": "five_star_candidate", "privacy_occlusion_likely": "true",
    "coverage_complete": "true", "coverage_issue": "", "cluster_position": "middle",
    "error": "",
    **dict.fromkeys((
        "manual_keep", "prior_protected", "event_buffer_protected", "permanent_protected",
        "recent_30d_protected", "deep_person_detected", "alarm_signal", "protected_keyword_signal",
        "child_detected", "child_activity", "family_arrival_signal",
    ), "false"),
}


def _validate_row(row, path, manifest):
    _require(all(row.get(k) == v for k, v in EXPECTED.items()), "未通过五星证据或存在保护信号")
    _require(row["model_sha256"] == rating.MODEL_SHA256, "模型摘要不符")
    _require(source_root(path) == rating.ROOM_ROOTS["bedroom"], "非卧室录像")
    _require(not any(k in str(path).casefold() for k in rating.PROTECTED_KEYWORDS), "保护关键词")
    _require(all(float(row[k]) == 0 for k in (
        "person_frame_hits", "face_frame_hits", "deep_person_full_frame_hits",
        "deep_person_crop_frame_hits", "child_probability")), "存在人物信号")
    _require(int(row["stage1_frames_read"]) == int(row["stage1_samples"]) >= 3
             and int(row["frames_read"]) == int(row["stage2_samples"]) >= 8
             and int(row["deep_person_samples"]) == manifest["deep_person_samples"] >= 4
             and 0 < float(row["deep_person_threshold"]) == manifest["deep_person_threshold"] <= 0.5,
             "抽帧不足或模型参数异常")
    start, end, left, right = (datetime.fromisoformat(row[k]) for k in
                               ("start_time", "end_time", "coverage_start", "coverage_end"))
    window = timedelta(minutes=manifest["event_buffer_minutes"])
    _require(all(t.tzinfo for t in (start, end, left, right))
             and start == rating.video_start(path) and start.year >= 2000
             and timedelta(seconds=1) <= end - start <= timedelta(seconds=180)
             and end < datetime.now(rating.SHANGHAI) - timedelta(days=30)
             and window >= timedelta(minutes=5) and left <= start - window and right >= end + window,
             "时间、保留期或上下文覆盖不合格")
    _require(source_file(path).stat().st_size == int(row["size_bytes"]) > 0
             and rating.file_digest(path) == row["source_sha256"], "录像与分析证据不符")


def validate_evidence(audit: Path, paths: list[Path]) -> None:
    """Caller binds both the manifest and audit hashes to the approved selection."""
    audit = local_file(audit)
    _require(audit.name == "v21-analysis.csv", "需要完整 V2.1 审计表")
    manifest = json.loads(local_file(audit.with_name("run-manifest.json")).read_text(encoding="utf-8"))
    _require(manifest["audit_sha256"] == rating.file_digest(audit)
             and manifest["person_model_sha256"] == rating.MODEL_SHA256, "审计或模型摘要不符")
    check_manual_keep(audit, paths)
    _require(set(manifest["context_csv"]) == set(manifest["context_digests"]), "缺少上下文摘要")
    for name, digest in manifest["context_digests"].items():
        _require(rating.file_digest(local_file(Path(name))) == digest, "上下文清单已变化")
    neighbors = {}
    for path in paths:
        identities = manifest["coverage_sources"].get(str(path), {})
        _require(str(path) in identities and len(identities) >= 3, "覆盖证据不完整")
        for name, identity in identities.items():
            _require(neighbors.setdefault(name, identity) == identity, "上下文身份冲突")
    for name, identity in neighbors.items():
        neighbor = source_file(Path(name))
        _require(neighbor.is_relative_to(rating.ROOM_ROOTS["bedroom"])
                 and list(rating.file_identity(neighbor.stat())) == identity, "邻片或原片已变化")
    wanted = {str(path): path for path in paths}
    _require(len(wanted) == len(paths) > 0, "空清单或重复选择")
    seen = set()
    with audit.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        _require(reader.fieldnames == rating.AUDIT_FIELDS, "审计版本或列不符")
        for row in reader:
            name = row["local_path"]
            _require(name and name not in seen and None not in row and None not in row.values(),
                     "重复或不完整的审计行")
            seen.add(name)
            if name in wanted:
                _validate_row(row, wanted[name], manifest)
    _require(wanted.keys() <= seen, "存在未经审计的路径")


def check_manual_keep(audit: Path, paths: list[Path]) -> None:
    manifest = json.loads(local_file(audit.with_name("run-manifest.json")).read_text(encoding="utf-8"))
    keep = manifest["manual_keep_file"]
    if keep is not None:
        file = local_file(Path(keep))
        _require(rating.file_digest(file) == manifest["manual_keep_sha256"]
                 and not set(file.read_text(encoding="utf-8").splitlines()).intersection(map(str, paths)),
                 "人工保留清单变化或命中")
