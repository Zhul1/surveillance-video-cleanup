#!/usr/bin/env python3
"""Build a deterministic, read-only stratified surveillance-video pilot list.

The list intentionally covers both authorized rooms, every available month, and
four hour bands.  It never opens, copies, moves, or changes a video.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from surveillance.safety.paths import open_output, write_text, output_file
from zoneinfo import ZoneInfo


VIDEO_SUFFIXES = {".mp4", ".mkv", ".mov", ".avi", ".dav", ".ts", ".m4v"}
TIMESTAMP_RE = re.compile(r"_(\d{10})(?:\D|$)")
TIMEZONE = ZoneInfo("Asia/Shanghai")
SKIP_DIRECTORIES = {"@eaDir", "#recycle", ".nas-video-cleanup-trash"}


@dataclass(frozen=True, slots=True)
class Scope:
    label: str
    root: Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--living-root", type=Path, required=True)
    parser.add_argument("--bedroom-root", type=Path, required=True)
    parser.add_argument("--per-room", type=int, default=500)
    parser.add_argument("--seed", type=int, default=20260802)
    parser.add_argument(
        "--exclude-list",
        type=Path,
        action="append",
        default=[],
        help="previous tab-separated pilot lists whose paths must not be sampled again",
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    return parser.parse_args()


def under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def timestamp_for(path: Path) -> int | None:
    match = TIMESTAMP_RE.search(path.name)
    if not match:
        return None
    timestamp = int(match.group(1))
    if not 946684800 <= timestamp < 4102444800:  # 2000-01-01 to 2100-01-01 UTC
        return None
    return timestamp


def stratum_for(path: Path) -> str:
    timestamp = timestamp_for(path)
    if timestamp is not None:
        moment = dt.datetime.fromtimestamp(timestamp, TIMEZONE)
        month = moment.strftime("%Y%m")
        band = moment.hour // 6
        return f"{month}-h{band}"
    for parent in path.parents:
        if re.fullmatch(r"20\d{4}", parent.name):
            return f"{parent.name}-unknown-hour"
    return "unknown-date"


def iter_videos(scope: Scope):
    # Prune NAS metadata/recycle directories before descending into them.  A
    # recursive glob only filters after descent and is prohibitively slow on
    # surveillance shares with @eaDir trees.
    for current, directory_names, file_names in os.walk(scope.root, topdown=True):
        directory_names[:] = [
            name for name in directory_names if name not in SKIP_DIRECTORIES
        ]
        parent = Path(current)
        for name in file_names:
            path = parent / name
            if path.suffix.lower() in VIDEO_SUFFIXES and not path.is_symlink():
                yield path


def load_excluded_paths(lists: list[Path]) -> set[str]:
    excluded: set[str] = set()
    for list_path in lists:
        with list_path.open(encoding="utf-8") as handle:
            for line in handle:
                value = line.rstrip("\n")
                if not value:
                    continue
                path_text = value.split("\t", 1)[-1]
                excluded.add(str(Path(path_text)))
    return excluded


def sample_scope(scope: Scope, per_room: int, seed: int, excluded: set[str]):
    groups: dict[str, list[Path]] = defaultdict(list)
    total = 0
    for path in iter_videos(scope):
        if not under(path, scope.root):
            raise RuntimeError(f"scope escape: {path}")
        if str(path) not in excluded:
            groups[stratum_for(path)].append(path)
        total += 1

    rng = random.Random(f"{seed}:{scope.label}")
    queues: list[deque[Path]] = []
    for key in sorted(groups):
        candidates = groups[key]
        rng.shuffle(candidates)
        queues.append(deque(candidates))

    selected: list[Path] = []
    while queues and len(selected) < per_room:
        next_queues: list[deque[Path]] = []
        for queue in queues:
            if len(selected) >= per_room:
                break
            if queue:
                selected.append(queue.popleft())
            if queue:
                next_queues.append(queue)
        queues = next_queues

    selected.sort()
    selected_counts = Counter(stratum_for(path) for path in selected)
    return selected, {
        "total_videos_seen": total,
        "excluded_from_prior_pilots": len(excluded),
        "available_strata": {key: len(value) for key, value in sorted(groups.items())},
        "selected_strata": dict(sorted(selected_counts.items())),
    }


def main() -> int:
    args = parse_args()
    args.out, args.report = output_file(args.out), output_file(args.report)
    if args.out == args.report:
        raise SystemExit("distinct output files required")
    if args.per_room < 1:
        raise SystemExit("--per-room must be positive")
    from surveillance.safety.paths import local_path, source_root
    for room in (args.living_root, args.bedroom_root):
        if room.absolute().parts[1:2] == ("Volumes",):
            source_root(room)
        else:
            local_path(room)
    scopes = [Scope("living", args.living_root.resolve()), Scope("bedroom", args.bedroom_root.resolve())]
    for scope in scopes:
        if not scope.root.is_dir():
            raise SystemExit(f"missing scope: {scope.root}")

    excluded = load_excluded_paths(args.exclude_list)
    selected_by_scope = {}
    report_scopes = {}
    for scope in scopes:
        selected, details = sample_scope(scope, args.per_room, args.seed, excluded)
        selected_by_scope[scope.label] = selected
        report_scopes[scope.label] = {"root": str(scope.root), "selected": len(selected), **details}

    with open_output(args.out) as handle:
        for label in ("living", "bedroom"):
            for path in selected_by_scope[label]:
                handle.write(f"{label}\t{path}\n")

    report = {
        "operation": "read_only_stratified_pilot_list",
        "seed": args.seed,
        "per_room_requested": args.per_room,
        "total_selected": sum(len(paths) for paths in selected_by_scope.values()),
        "scopes": report_scopes,
        "safety": {"videos_opened": False, "videos_moved": 0, "videos_deleted": 0},
    }
    write_text(args.report, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
