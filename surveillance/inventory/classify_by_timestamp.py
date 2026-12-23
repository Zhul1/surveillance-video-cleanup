#!/usr/bin/env python3
"""Preview timestamp-based organization. Only frozen batches may execute moves."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from surveillance.safety.paths import open_output, write_text, output_file, source_root
from dataclasses import dataclass
from pathlib import Path
from typing import DefaultDict, Sequence
from zoneinfo import ZoneInfo


TIMESTAMP_RE = re.compile(r"_(\d{10})(?:\D|$)")
TIMEZONE = ZoneInfo("Asia/Shanghai")
SKIP_DIRS = {"@eaDir", "#recycle", ".nas-video-cleanup-trash"}
SKIP_FILES = {".DS_Store"}
MIN_TIMESTAMP = int(dt.datetime(2000, 1, 1, tzinfo=TIMEZONE).timestamp())
MAX_TIMESTAMP = int(dt.datetime(2100, 1, 1, tzinfo=TIMEZONE).timestamp())


@dataclass(frozen=True, slots=True)
class Scope:
    source: Path
    room: Path
    label: str


@dataclass(frozen=True, slots=True)
class Entry:
    source: Path
    desired: Path
    room: str
    timestamp: int | None
    already_sorted: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true", help="disabled: use surveillance.safety.batch")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--issues", type=Path, required=True)
    return parser.parse_args()


def timestamp_from_name(name: str) -> int | None:
    match = TIMESTAMP_RE.search(name)
    if not match:
        return None
    value = int(match.group(1))
    if not MIN_TIMESTAMP <= value < MAX_TIMESTAMP:
        return None
    return value


def desired_path(scope: Scope, source: Path) -> tuple[Path, int | None]:
    timestamp = timestamp_from_name(source.name)
    if timestamp is None:
        return scope.room / "_日期待确认" / source.name, None
    moment = dt.datetime.fromtimestamp(timestamp, TIMEZONE)
    return (
        scope.room
        / moment.strftime("%Y")
        / moment.strftime("%Y%m")
        / moment.strftime("%Y%m%d")
        / moment.strftime("%Y%m%d%H")
        / source.name,
        timestamp,
    )


def under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def scan_scope(
    scope: Scope,
    entries: list[Entry],
    leaf_directories: set[Path],
    excluded_parents: set[Path],
) -> Counter[str]:
    counts: Counter[str] = Counter()
    for current, directory_names, file_names in os.walk(scope.room, topdown=True):
        directory_names[:] = [name for name in directory_names if name not in SKIP_DIRS]
        parent = Path(current)
        if not directory_names:
            leaf_directories.add(parent)
        for name in file_names:
            source = parent / name
            if name in SKIP_FILES:
                counts["metadata_skipped"] += 1
                excluded_parents.add(parent)
                continue
            # os.walk already obtained this directory listing.  Avoid a second
            # NAS round trip (lstat) for every one of the 500k+ items; exclusive
            # rename remains the authoritative and safe operation-time check.
            destination, timestamp = desired_path(scope, source)
            if not under(destination, scope.source):
                raise RuntimeError(f"destination escaped authorized scope: {destination}")
            already_sorted = source == destination
            entries.append(
                Entry(source, destination, scope.label, timestamp, already_sorted)
            )
            counts["managed_files"] += 1
            counts["already_sorted" if already_sorted else "moves_planned"] += 1
            counts["dated" if timestamp is not None else "date_unresolved"] += 1
    return counts


def identify_directory_moves(
    entries: Sequence[Entry],
    leaf_directories: set[Path],
    excluded_parents: set[Path],
) -> dict[Path, Path]:
    by_source: DefaultDict[Path, list[Entry]] = defaultdict(list)
    destination_sources: DefaultDict[Path, set[Path]] = defaultdict(set)
    for entry in entries:
        if entry.already_sorted:
            continue
        source_parent = entry.source.parent
        destination_parent = entry.desired.parent
        by_source[source_parent].append(entry)
        destination_sources[destination_parent].add(source_parent)

    candidates: dict[Path, Path] = {}
    for source_parent, members in by_source.items():
        if source_parent not in leaf_directories or source_parent in excluded_parents:
            continue
        destination_parents = {member.desired.parent for member in members}
        if len(destination_parents) != 1:
            continue
        destination_parent = next(iter(destination_parents))
        if source_parent == destination_parent or destination_parent.exists():
            continue
        if destination_sources[destination_parent] != {source_parent}:
            continue
        # Every managed item in this leaf is represented in members; otherwise
        # scan_scope would have marked the parent as excluded.
        candidates[source_parent] = destination_parent
    return candidates


def write_plan(
    plan_path: Path, entries: Sequence[Entry], directory_moves: dict[Path, Path]
) -> None:
    with open_output(plan_path) as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            ["room", "source", "destination", "timestamp", "planned_action"]
        )
        for entry in entries:
            if entry.already_sorted:
                action = "already_sorted"
            elif entry.source.parent in directory_moves:
                action = "move_with_directory"
            else:
                action = "move_file"
            writer.writerow(
                [
                    entry.room,
                    str(entry.source),
                    str(entry.desired),
                    entry.timestamp if entry.timestamp is not None else "",
                    action,
                ]
            )


def main() -> int:
    args = parse_args()
    if args.execute:
        raise SystemExit("Preview only. Use surveillance.safety.batch")
    args.plan, args.report, args.issues = map(output_file, (args.plan, args.report, args.issues))
    if len({args.plan, args.report, args.issues}) != 3:
        raise SystemExit("distinct output files required")
    if args.workers < 1 or args.workers > 32:
        raise SystemExit("--workers must be between 1 and 32")

    scopes = [
        Scope(Path("/Volumes/Videos/监控视频"), Path("/Volumes/Videos/监控视频/客厅"), "客厅"),
        Scope(
            Path("/Volumes/TV_Shows/监控视频"),
            Path("/Volumes/TV_Shows/监控视频/卧室"),
            "卧室",
        ),
    ]
    for scope in scopes:
        source_root(scope.room)
        if not scope.source.is_dir() or not scope.room.is_dir():
            raise SystemExit(f"required NAS path is unavailable: {scope.source} / {scope.room}")

    started = time.time()
    entries: list[Entry] = []
    leaf_directories: set[Path] = set()
    excluded_parents: set[Path] = set()
    before: Counter[str] = Counter()
    print("scanning authorized NAS folders...", flush=True)
    for scope in scopes:
        counts = scan_scope(scope, entries, leaf_directories, excluded_parents)
        before.update(counts)
        print(f"{scope.label}: {counts['managed_files']:,} managed files", flush=True)

    directory_moves = identify_directory_moves(
        entries, leaf_directories, excluded_parents
    )
    write_plan(args.plan, entries, directory_moves)
    print(
        f"plan saved: {args.plan}; files={len(entries):,}; "
        f"whole directories={len(directory_moves):,}",
        flush=True,
    )

    movement: Counter[str] = Counter()
    issues: list[tuple[str, str, str]] = []
    after = Counter()

    with open_output(args.issues) as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["type", "path", "detail"])
        writer.writerows(issues)

    report = {
        "operation": "classify_by_filename_timestamp",
        "execute": args.execute,
        "authorized_scopes": [str(scope.source) for scope in scopes],
        "destination_pattern": "地点/YYYY/YYYYMM/YYYYMMDD/YYYYMMDDHH/文件",
        "timezone": str(TIMEZONE),
        "started_at": dt.datetime.fromtimestamp(started, TIMEZONE).isoformat(),
        "finished_at": dt.datetime.now(TIMEZONE).isoformat(),
        "elapsed_seconds": round(time.time() - started, 3),
        "before": dict(before),
        "movement": dict(movement),
        "after": dict(after),
        "directory_moves_planned": len(directory_moves),
        "issues": len(issues),
        "plan_path": str(args.plan),
        "issues_path": str(args.issues),
        "safety": {
            "files_deleted": 0,
            "directories_deleted": 0,
            "overwrite_allowed": False,
            "empty_source_directories_removed": False,
            "recycle_bin_touched": False,
        },
    }
    write_text(args.report, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
