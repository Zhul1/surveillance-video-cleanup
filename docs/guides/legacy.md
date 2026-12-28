# Web 与旧命令迁移指南

第一阶段保留原调用路径，取消旧入口的直接移动和删除能力。以下命令从仓库根目录运行。它们只预览原片，报告、日志及画册会写入本机。使用本机合成样本或本次明确允许的录像范围，避免把回收站或元数据目录作为输入。

## Web 查询

运行 `.venv/bin/python app/server.py`，按终端提示打开 127.0.0.1 的端口。基础查询使用 Python 标准库。可暂停、继续或停止任务，短暂断线后支持重新查询。大小、日期、旧录像、空文件与首尾帧相似度均为查询条件。首尾帧查询需要 ffmpeg 与 ffprobe。

- 选择明确的本机目录，或通过挂载校验的已授权摄像头子目录。排除链接、回收站和元数据目录。读目录失败时任务报错，避免把未完成的盘点当作完整结果。
- 页面使用异步 /api/analyze/start 和 /api/analyze/status。结果表和命中表各最多显示 5,000 条，统计仍覆盖已分析项。截断时请缩小范围重新分析。改变目录会清空旧结果，修改保护词、格式、归档粒度或新增首尾帧检测后需要重新扫描。
- 预览、访达定位和外部播放只接收异步结果的 media_id。原始路径不能直接请求播放。任务被回收、文件被替换或挂载失效后需要重新扫描。旧同步查询仍可用于统计。
- API 结果使用 `matches`、`match_reasons`、`match_count`、`match_size_gb` 取代原 candidates、candidate_reasons、candidate_count、candidate_size_gb。
- /api/organize 只返回预演，/api/delete 不处理文件。页面已移除直接删除功能。
- 旧查询无法判断人物、事件或五星资格。需要审核时使用 [V2.1](v21.md)，真实变更走 [冻结批次](batches.md)。

## 原有脚本

| 入口 | 现在的行为 |
| --- | --- |
| scripts/move_by_size.sh | 读取 SOURCE_BASE、TRASH_BASE 和 SIZE_THRESHOLD_BYTES，打印预演路径。TRASH_BASE 只参与拼接 |
| scripts/sort_into_months.sh | 按 SOURCE_BASE 预演小时目录的月份归属 |
| scripts/classify_by_timestamp.py | 只输出计划、问题表及报告，拒绝 --execute |
| scripts/scan_videos.py | 传统 Haar、HOG 和运动扫描。--move-empty 始终只预演，SSH 参数不能触发搬移 |
| scripts/run_monthly_cleanup.sh | 按 MONTHS 扫描并预演，要求新建本地 OUTPUT_DIR 和默认进度日志 |

前两项默认 DRY_RUN=1，月度脚本默认 MOVE_DRY_RUN=1。指定 0 会报错。旧脚本输出不能用作执行授权。预筛新增 samples 列，旧 CSV 请用新文件名重跑。仅在同一任务、输入和参数不变时使用 --resume 续写兼容的本机 CSV。

```bash
SOURCE_BASE="$PWD/data/fixtures" TRASH_BASE="$PWD/data/preview" DRY_RUN=1 ./scripts/move_by_size.sh
SOURCE_BASE="$PWD/data/fixtures" DRY_RUN=1 ./scripts/sort_into_months.sh
.venv/bin/python scripts/scan_videos.py --help
```

传统扫描器的 --list 每行一个映射前的绝对路径，--remote-prefix 与 --local-prefix 分别为映射前后根目录。选用 Apple Vision 时先在 macOS 上运行 `swiftc vision/person_detect.swift -o vision/person_detect`，再传入 `--vision-confirm --vision-detector ./vision/person_detect`。它与 V2.1 使用的 ONNX 模型独立。
