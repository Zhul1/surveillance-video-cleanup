#!/usr/bin/env python3
"""Build a grouped, read-only review gallery for V2.1 four-star candidates."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import html
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from surveillance.safety.paths import new_output_dir, video_input, write_jpeg, open_output, write_text


ROOM_LABELS = {"living": "客厅", "bedroom": "卧室"}
DURATION_LABELS = {
    "le1": "≤1分钟",
    "1to3": "1–3分钟",
    "3to5": "3–5分钟",
    "gt5": ">5分钟",
}


def static_duration(row: dict[str, str]) -> tuple[float, str]:
    clip_seconds = max(
        1.0,
        (dt.datetime.fromisoformat(row["end_time"]) - dt.datetime.fromisoformat(row["start_time"])).total_seconds(),
    )
    cluster_size = max(1, int(float(row.get("cluster_size") or 1)))
    # V2.1 clusters are minute-scale camera segments. Single clips use their
    # observed duration; multi-clip clusters use one minute per segment.
    seconds = clip_seconds if cluster_size == 1 else max(clip_seconds, cluster_size * 60.0)
    if seconds <= 60:
        bucket = "le1"
    elif seconds <= 180:
        bucket = "1to3"
    elif seconds <= 300:
        bucket = "3to5"
    else:
        bucket = "gt5"
    return round(seconds, 1), bucket


def people_possible(row: dict[str, str]) -> tuple[str, str]:
    detector_evidence = (
        int(float(row.get("person_frame_hits") or 0)) > 0
        or int(float(row.get("face_frame_hits") or 0)) > 0
        or row.get("deep_person_detected") == "true"
        or row.get("child_detected") == "true"
        or row.get("child_activity") == "true"
        or row.get("family_arrival_signal") == "true"
        or row.get("alarm_signal") == "true"
    )
    # Four-star rows have no confirmed detector hit by construction. Living
    # room clips and borderline multi-clip/visual cases remain possible-person
    # review items even when the detector is negative.
    borderline = (
        row.get("scope") == "living"
        or int(float(row.get("cluster_size") or 1)) > 1
        or float(row.get("motion_avg") or 0) >= 0.0008
        or float(row.get("blur_median") or 0) < 80
        or float(row.get("brightness_range") or 0) > 15
    )
    if detector_evidence:
        return "evidence", "检测到人物证据"
    if borderline:
        return "possible", "可能有人（人工确认）"
    return "none", "未发现人物证据"


def enrich(row: dict[str, str]) -> dict[str, str]:
    seconds, duration_bucket = static_duration(row)
    people_bucket, people_label = people_possible(row)
    enriched = dict(row)
    enriched.update(
        {
            "room_label": ROOM_LABELS.get(row["scope"], row["scope"]),
            "static_duration_seconds": f"{seconds:.1f}",
            "static_duration_group": duration_bucket,
            "static_duration_label": DURATION_LABELS[duration_bucket],
            "people_group": people_bucket,
            "people_label": people_label,
        }
    )
    return enriched


def thumbnail(row: dict[str, str], target_dir: Path) -> tuple[str, str]:
    import cv2
    import numpy as np

    from surveillance.analysis.analyze_v21 import sample_frames

    source = row["local_path"]
    frames, _ = sample_frames(str(video_input(Path(source))), 3)
    if not frames:
        raise RuntimeError("no readable frames")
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
    label = np.full((42, strip.shape[1], 3), 245, dtype=np.uint8)
    text = f"4-star {row['scope']} {row['static_duration_label']} {row['people_group']}"
    cv2.putText(label, text[:74], (8, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (25, 25, 25), 1, cv2.LINE_AA)
    card = cv2.vconcat([label, strip])
    token = hashlib.sha1(source.encode("utf-8")).hexdigest()[:16] + ".jpg"
    destination = target_dir / token
    write_jpeg(destination, card, 76)
    return source, token


def card(row: dict[str, str], token: str) -> str:
    room = html.escape(row["room_label"])
    duration = html.escape(row["static_duration_label"])
    people = html.escape(row["people_label"])
    reasons = html.escape(row.get("reasons", "").replace("|", " · "))
    source = html.escape(row["local_path"])
    return f"""<article class=\"card\" data-room=\"{html.escape(row['scope'])}\" data-duration=\"{html.escape(row['static_duration_group'])}\" data-people=\"{html.escape(row['people_group'])}\">
<img loading=\"lazy\" src=\"thumbs/{html.escape(token)}\" alt=\"{room} {duration} {people}\">
<div class=\"body\"><div class=\"badges\"><span class=\"star\">★★★★</span><span>{room}</span><span>{duration}</span><span>{people}</span></div>
<p class=\"path\">{source}</p><p class=\"reasons\">{reasons}</p>
<dl><dt>Motion</dt><dd>{float(row['motion_avg']):.6f}</dd><dt>SSIM</dt><dd>{float(row['ssim_avg']):.4f}</dd><dt>Blur</dt><dd>{float(row['blur_median']):.1f}</dd><dt>Cluster</dt><dd>{int(float(row['cluster_size']))} 段</dd></dl></div></article>"""


def write_gallery(out_dir: Path, rows: list[dict[str, str]], thumbnails: dict[str, str]) -> None:
    gallery = out_dir / "gallery"
    cards = [card(row, thumbnails[row["local_path"]]) for row in rows if row["local_path"] in thumbnails]
    document = f"""<!doctype html>
<html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">
<title>Surveillance Cleaner V2.1 四星复核画册</title>
<style>
:root{{--bg:#f3f1eb;--card:#fff;--ink:#17201e;--muted:#68716e;--accent:#0d6b57;--warn:#a14f2e}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,\"PingFang SC\",sans-serif}}
header{{position:sticky;top:0;z-index:2;background:rgba(243,241,235,.96);backdrop-filter:blur(12px);padding:22px max(24px,4vw);border-bottom:1px solid #d9d5cb}}
h1{{margin:0 0 6px;font-size:26px}} header p{{margin:4px 0;color:var(--muted)}}
.filter-row{{display:flex;gap:7px;align-items:center;margin-top:12px;flex-wrap:wrap}} .filter-label{{font-weight:600;color:#34403c;margin-right:3px}}
button{{border:1px solid #c8c3b8;background:#fff;border-radius:999px;padding:7px 13px;cursor:pointer}} button.active{{background:var(--accent);color:#fff;border-color:var(--accent)}}
#count{{font-weight:600;color:var(--accent);margin-top:14px}} main{{padding:24px max(24px,4vw);display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:18px}}
.card{{background:var(--card);border:1px solid #dedad1;border-radius:16px;overflow:hidden;box-shadow:0 5px 18px rgba(42,46,44,.06)}} img{{display:block;width:100%;background:#111}}
.body{{padding:14px}} .badges{{display:flex;gap:6px;flex-wrap:wrap}} .badges span{{background:#edf4f1;color:var(--accent);padding:3px 8px;border-radius:999px;font-size:12px}}
.badges .star{{background:#fff0ea;color:var(--warn)}} .path{{font-family:ui-monospace,SFMono-Regular,monospace;font-size:11px;word-break:break-all;color:var(--muted)}} .reasons{{min-height:42px}}
dl{{display:grid;grid-template-columns:auto 1fr auto 1fr;gap:4px 8px;margin:0}} dt{{color:var(--muted)}} dd{{margin:0;font-variant-numeric:tabular-nums}} .hidden{{display:none}}
</style></head><body>
<header><h1>四星候选复核画册 · V2.1</h1><p>共 {len(rows)} 条；只读审核页面，未执行任何 NAS 操作。</p><p>“可能有人”是保守人工复核分组，不是人物识别结论。</p>
<div class=\"filter-row\"><span class=\"filter-label\">房间</span><button data-group=\"room\" data-value=\"all\" class=\"active\">全部</button><button data-group=\"room\" data-value=\"living\">客厅</button><button data-group=\"room\" data-value=\"bedroom\">卧室</button></div>
<div class=\"filter-row\"><span class=\"filter-label\">静态时长</span><button data-group=\"duration\" data-value=\"all\" class=\"active\">全部</button><button data-group=\"duration\" data-value=\"le1\">≤1分钟</button><button data-group=\"duration\" data-value=\"1to3\">1–3分钟</button><button data-group=\"duration\" data-value=\"3to5\">3–5分钟</button><button data-group=\"duration\" data-value=\"gt5\">&gt;5分钟</button></div>
<div class=\"filter-row\"><span class=\"filter-label\">人物可能性</span><button data-group=\"people\" data-value=\"all\" class=\"active\">全部</button><button data-group=\"people\" data-value=\"possible\">可能有人</button><button data-group=\"people\" data-value=\"none\">未发现人物证据</button><button data-group=\"people\" data-value=\"evidence\">检测到人物证据</button></div>
<div id=\"count\"></div></header><main>{''.join(cards)}</main>
<script>
const state={{room:'all',duration:'all',people:'all'}};
const cards=[...document.querySelectorAll('.card')];
function apply(){{let visible=0;cards.forEach(card=>{{const ok=Object.entries(state).every(([key,value])=>value==='all'||card.dataset[key]===value);card.classList.toggle('hidden',!ok);if(ok)visible++;}});document.querySelector('#count').textContent=`当前显示 ${{visible}} / ${{cards.length}} 条`;}}
document.querySelectorAll('button[data-group]').forEach(button=>button.addEventListener('click',()=>{{const group=button.dataset.group;state[group]=button.dataset.value;document.querySelectorAll(`button[data-group=\"${{group}}\"]`).forEach(item=>item.classList.toggle('active',item===button));apply();}}));
apply();
</script></body></html>"""
    write_text(gallery / "index.html", document)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-csv", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--expected-count", type=int, default=616, help="expected number of four-star rows; guards against feeding a wrong CSV")
    args = parser.parse_args()
    if args.out_dir.exists():
        raise SystemExit(f"refusing existing output directory: {args.out_dir}")
    with args.analysis_csv.open(encoding="utf-8", newline="") as handle:
        rows = [enrich(row) for row in csv.DictReader(handle) if row.get("star_rating") == "4"]
    if len(rows) != args.expected_count:
        raise SystemExit(f"expected {args.expected_count} four-star rows, found {len(rows)}")
    rows.sort(key=lambda row: (row["scope"], row["people_group"], row["static_duration_group"], -float(row["static_duration_seconds"]), row["local_path"]))
    args.out_dir = new_output_dir(args.out_dir)
    gallery = args.out_dir / "gallery"
    thumbs = gallery / "thumbs"
    new_output_dir(gallery)
    new_output_dir(thumbs)
    thumbnails: dict[str, str] = {}
    failures: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 6))) as pool:
        futures = {pool.submit(thumbnail, row, thumbs): row for row in rows}
        for index, future in enumerate(as_completed(futures), start=1):
            row = futures[future]
            try:
                source, token = future.result()
                thumbnails[source] = token
            except Exception as exc:
                failures.append({"path": row["local_path"], "error": repr(exc)})
            if index % 50 == 0 or index == len(rows):
                print(f"thumbnails={index}/{len(rows)} created={len(thumbnails)} failed={len(failures)}", flush=True)
    fields = list(rows[0].keys()) + ["thumbnail"]
    with open_output(args.out_dir / "review-4star-candidates.csv") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "thumbnail": thumbnails.get(row["local_path"], "")})
    write_text(gallery / "thumbnail-errors.json", json.dumps(failures, ensure_ascii=False, indent=2) + "\n")
    write_gallery(args.out_dir, rows, thumbnails)
    room_counts = Counter(row["room_label"] for row in rows)
    duration_counts = Counter(row["static_duration_label"] for row in rows)
    people_counts = Counter(row["people_label"] for row in rows)
    report = {
        "operation": "v21_four_star_review_gallery",
        "input_rows": len(rows),
        "room_counts": dict(room_counts),
        "static_duration_counts": dict(duration_counts),
        "people_group_counts": dict(people_counts),
        "thumbnails_requested": len(rows),
        "thumbnails_created": len(thumbnails),
        "thumbnail_failures": len(failures),
        "nas_mutation": {"moved": 0, "deleted": 0},
        "static_duration_definition": "single clip observed duration; multi-clip cluster estimated as max(observed clip duration, cluster_size * 60 seconds)",
        "people_possible_definition": "living-room or borderline motion/cluster/blur/brightness signal; detector-positive rows would also qualify",
    }
    write_text(args.out_dir / "review-report.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    report_md = f"""# V2.1 四星候选第二批复核画册

共 **{len(rows):,}** 条四星候选，生成缩略图 **{len(thumbnails):,}** 张，失败 **{len(failures):,}** 张。

## 分组统计

- 房间：{dict(room_counts)}
- 静态时长：{dict(duration_counts)}
- 人物可能性：{dict(people_counts)}

“可能有人（人工确认）”是保守分组：客厅录像、连续多片段、边界运动/模糊/亮度变化会进入该组；它不是人物识别结论。

静态时长对单段录像使用观测时长；多段连续静态簇按 `cluster_size × 60 秒` 估算，并与观测时长取较大值。

本批次只读取分析 CSV 和仍存在的四星候选源文件，NAS 移动 0 条、删除 0 条。
"""
    write_text(args.out_dir / "report.md", report_md)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
