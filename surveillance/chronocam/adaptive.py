"""Second look for isolated human detections. No motion or audio gate."""

from .highlights import signals

BASE = (0.18, 0.53, 0.89)
EXTRA = (0.04, 0.76)


def needs_second_look(poses):
    if len(poses) != len(BASE) or not all(poses):
        raise ValueError("incomplete first pass")
    person = any(frame[k] for frame in poses for k in ("faces", "people", "poses"))
    return person and not any(any(signals(frame).values()) for frame in poses)


def combine(times, poses, extra_times, extra_poses):
    if len(extra_poses) != len(extra_times) or not all(extra_poses):
        raise ValueError("incomplete second pass")
    result = dict(zip(times, poses, strict=True))
    for t, pose in zip(extra_times, extra_poses, strict=True):
        result.setdefault(t, pose)
    return dict(sorted(result.items()))
