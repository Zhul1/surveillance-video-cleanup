"""Read only indexed sync packets for non-reordered H.264/HEVC in trusted MP4 files."""

import os
import re

import av

from surveillance.safety.paths import local_path, write_jpeg

from .adaptive import BASE
from .sources import absolute, check_components


def sample(p, tmp, targets=BASE, prefix=""):
    if not re.fullmatch(r"[\w.-]*", prefix):
        raise ValueError("无效的抽帧前缀")
    tmp = local_path(tmp)
    p = absolute(p)
    check_components(p, source=True)
    if not p.is_file() or p.stat().st_nlink != 1:
        raise ValueError("源片必须是独立的常规文件")
    with (
        p.open("rb", buffering=0) as handle,
        av.open(
            handle,
            format="mov",
            buffer_size=16384,
            options={
                "protocol_whitelist": "file,pipe",
                "analyzeduration": "1",
                "probesize": "32768",
            },
        ) as a,
    ):
        v = a.streams.video[0]
        ctx = v.codec_context
        ctx.thread_count = 1
        if ctx.has_b_frames or not v.duration or ctx.name not in ("hevc", "h264"):
            raise ValueError
        duration = float(v.duration * v.time_base)
        if not 1 <= duration <= 600:
            raise ValueError
        offset = v.start_time or 0
        keys = [
            (k.timestamp, k.pos, k.size)
            for k in v.index_entries
            if k.is_keyframe and not k.is_discard
        ]
        times = []
        imgs = []
        for x in targets:
            ts, pos, size = max(k for k in keys if k[0] <= offset + int(x * v.duration))
            if not 0 < size < 8388608 or pos < 0:
                raise ValueError
            raw = os.pread(handle.fileno(), size, pos)
            if len(raw) != size:
                raise ValueError
            pkt = av.Packet(raw)
            pkt.dts = pkt.pts = ts
            ff = ctx.decode(pkt) + ctx.decode(None)
            ctx.flush_buffers()
            if len(ff) != 1 or not ff[0].key_frame or ff[0].is_corrupt:
                raise ValueError
            t = float((ts - offset) * v.time_base)
            if (
                t < 0
                or abs(t - duration * x) > duration * 0.17
                or times
                and t <= times[-1]
            ):
                raise ValueError
            times.append(round(t, 3))
            dst = tmp / f"{prefix}{len(times)}.jpg"
            write_jpeg(
                dst,
                ff[0].reformat(width=640, height=360, format="bgr24").to_ndarray(),
                quality=93,
            )
            imgs.append(dst)
        return duration, times, imgs
