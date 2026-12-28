# ChronoCam 操作指南

ChronoCam 从整库录像中生成可独立观看的事件副本。默认只读分析。源文件始终原位保留，因此导出会增加本机空间占用，原盘不会自动释放容量。此工具与原 V2.1 评级和 8765 工作台独立。

## 1. 准备环境和工作目录

1. 安装 Python 3.11 或以上版本，Apple Silicon 选原生 arm64，Windows AMD 选 64 位 Python。准备含 ffmpeg、ffprobe 的 FFmpeg，并确保两个命令都在 PATH 中。macOS 已有 Homebrew 时可运行 `brew install ffmpeg`。Windows 可使用 `winget install --id Gyan.FFmpeg -e`，重开终端。分别执行 `ffmpeg -version` 和 `ffprobe -version`。
2. 在项目根目录运行 [README](../../README.md) 中的安装脚本。只使用工具可省略 `--dev`。安装依赖时可能访问包仓库，分析时无需互联网。分析器不下载权重，不上传视频、音频、图像或检测结果。
3. 优先使用本机私有、非云同步的工作目录。每个任务使用独立的空目录，不能和源目录嵌套。已有同配置任务可复用。使用自己创建的任务库，不要打开从他人处取得的 SQLite 文件。macOS 输出要求系统数据卷，Windows 使用本机固定磁盘。模型也放本地。避免共享电脑的其他用户访问任务目录或本机端口。
4. 用系统文件管理器挂载 NAS 或外接盘，核对设备与目录，建议挂载为只读。只指定这次需要处理的相机和时间范围。先选几分钟，抽查白天、夜晚、睡眠及真实人物活动。不要直接用整盘做第一次试验。

### 无需原片的演示

```bash
.venv/bin/python scripts/chronocam_demo.py --port 8788
```

脚本用 FFmpeg 的 libx264 和 AAC 在本机临时目录生成 6 段录像。查看终端打印的演示目录，里面的 `source` 是合成输入，`work` 是任务目录。浏览器访问 [127.0.0.1:8788](http://127.0.0.1:8788/)。应看到运动、声音和跨文件事件，摄像头 B 中两段连续录像共用一个事件号。用 `--no-serve` 仅生成演示和报告。每次演示使用新目录，退出后可按终端路径查阅。

## 2. 首次分析

macOS 示例，运行前替换源目录。以下命令从仓库根目录执行。

```bash
.venv/bin/python -m surveillance.chronocam scan "/Volumes/示例硬盘/录像/摄像头A" \
  --work data/runs/cam-01 --workers 2 --fps 4 --area 0.003 --delta 18 \
  --before 3 --after 5 --audio-db -38 --dry-run
```

Windows PowerShell 示例。其余命令将 `.venv/bin/python` 替换为 `.venv\Scripts\python.exe` 即可。

```powershell
.venv\Scripts\python.exe -m surveillance.chronocam scan "E:\录像\摄像头A" --work "C:\ChronoCam\cam-01" --workers 2 --audio-db -38 --dry-run
.venv\Scripts\python.exe -m surveillance.chronocam serve --work "C:\ChronoCam\cam-01"
```

`scan` 即使省略 `--dry-run` 也只生成索引和报告。递归读取 MP4、MOV、M4V、MKV、AVI、TS、MTS 和 H.264 / H.265 裸流等。解码能力取决于 FFmpeg。跳过回收站、@eaDir、链接、跨设备子挂载和多硬链接文件。缺失、加密、损坏或其他解码异常不得当成静止。

| 输入形式示例 | 时间解释 |
| --- | --- |
| `客厅/2024010108/02M03S.mp4`、`客厅/20240101/08/0203.mp4` | 2024 年 1 月 1 日 08:02:03 |
| `客厅/20240101/080203.mp4`、`客厅/2024-01-01_08-02-03.mp4` | 同上，按 UTC+8 |
| `客厅/clip_1704067200.mp4` 或 13 位毫秒时间戳 | Unix 时间转换到 UTC+8 |
| 未识别、无效日期 | 标记时间未知，独立处理，不用文件修改时间推测 |

优先识别文件名完整日期时间，其次 Unix 时间戳，再用日期目录与短文件名。默认使用日期目录之前的相对目录作为摄像头标识，直接选择摄像头时保留根目录名称。原始完整路径、相机、时间都写入清单。不同机型和固件可能有不同布局，如显示错误，先按相机拆开目录范围核对。同一目录混放不同摄像头且只靠文件名前缀区分时不适合合批。

## 3. 调校与保护

| 选项 | 默认 | 使用方法 |
| --- | --- | --- |
| `--fps` | 4 | 每秒分析 1–30 帧。提高可覆盖更短的动作，增加算力开销 |
| `--delta` | 18 | 亮度差阈值 1–255，越小越敏感 |
| `--area` | 0.003 | 区域内变化像素至少占 0.3%。越小越敏感 |
| `--roi X1 Y1 X2 Y2` | 0 0 1 1 | 左上到右下的归一化坐标，如 `--roi 0 0.1 1 1` 可跳过顶部时钟。仅限运动检测 |
| `--before`、`--after` | 3、5 | 每侧 0–3600 秒。跨文件仅传播到时间严格连续的同摄像头录像 |
| `--audio-db` | 关闭 | 如 `-38`。第一音轨转单声道 16 kHz，每 0.25 秒计算 RMS。数值越负越敏感，风扇等底噪也会触发。命中时保护整段 |
| `--yolo` | 关闭 | 指定可信的本机 COCO 80 类 YOLOv8 或 YOLO11 检测 ONNX。固定 640×640，输出 [1,84,N] 或 [1,N,84]，不含 NMS。OpenCV DNN 在 CPU 上做全画面检测 |
| `--confidence` | 0.30 | 人、猫、狗、鸟任一分数达阈值即保留整段。降低阈值增加召回和误报 |
| `--hw` | none | macOS 可试 `videotoolbox`，Windows AMD 可试 `d3d11va`。仅请求硬件解码，实际取决于驱动和 FFmpeg。先用 `ffmpeg -hwaccels` 查看可用项 |
| `--workers`、`--retries` | 2、1 | 进程数 1–32，额外重试 0–5 次。每个工作进程独立加载模型，NAS 或内存受限时先用 1 |

```bash
.venv/bin/python -m surveillance.chronocam scan "/path/to/camera" --work data/runs/cam-ai \
  --yolo "/path/to/yolo.onnx" --confidence 0.25 --audio-db -38 --hw videotoolbox
```

YOLO 在运动判断之前无需触发条件，静止人物也会参与检测。模型文件以 SHA-256 绑定配置。不支持的模型、推理或解码失败会进入异常清单，不能静默回退成阴性。未配置模型时无法可靠保护静止人物。较小或遮挡的人、很短的动作、采样间隙都可能漏检。近期、报警关键词、未知时间和异常在清单中单独提示。保护关键词触发整段事件，近期或未知时间本身仅作风险提示。所有原片都保留。

分析用 OpenCV 比较相邻帧及参考帧，跨文件使用低分辨率首尾亮度比较，SQLite 中的这些特征也属私有数据。按同摄像头前一视频轨结束时间等于后一开始时间分组，以微秒为比较精度。遇到缺口、重叠、未知时长、未知起点或异常则断开。合并重叠缓冲，按源片拆回区间。相机自身时钟错误、文件内部丢帧或容器错误可能影响推断。任何情况下均不串接成一条长视频。

## 4. 进度、暂停、续跑

任务开始后另开终端，按需执行以下命令。

```bash
.venv/bin/python -m surveillance.chronocam status --work data/runs/cam-01
.venv/bin/python -m surveillance.chronocam pause --work data/runs/cam-01
.venv/bin/python -m surveillance.chronocam resume --work data/runs/cam-01 --workers 2 --retries 2
```

暂停会停止继续派发，最多等待 2 × 进程数的在途文件。等出现“已暂停”或原进程退出再恢复。整理事件和写报告时请等本阶段完成。强制中断后也可执行 `resume`。恢复重新枚举目录，按路径、设备、文件号、字节数、修改与状态时间复用已完成项，重试异常和未完成文件。检查点粒度为单文件，不从文件内部某帧恢复。重新挂载导致设备号变化、修改模型或检测参数时使用新的工作目录。单目录仅允许一个分析或导出任务。

## 5. 人工复核与导出

```bash
.venv/bin/python -m surveillance.chronocam serve --work data/runs/cam-01 --port 8788
```

服务只绑定 127.0.0.1。不要公开转发端口。页面按 40 条分页，每 3 秒刷新。先筛选检测异常，再检查事件、时间未知和静止片段。点击事件色块跳到原片对应位置。播放取决于浏览器的容器和编码支持。HEVC、裸流等不兼容时使用本机播放器按清单路径查看。

任务完成后可标记“整段保留”“稍后复核”或“撤销标记”。前者在下次导出时覆盖剪切范围，后两者不额外导出整片。标记马上写入 SQLite。扫描清单是当次快照，标记后重新 `resume` 可更新清单。事件占比按计划区间时长除以成功分析录像时长，包含缓冲，不含人工扩展或关键帧偏移。

```bash
.venv/bin/python -m surveillance.chronocam export --work data/runs/cam-01
```

导出全部成功分析的事件和人工保留整片。失败文件留在原处，需检查异常。每次导出写到独立目录，重复执行会产生新的副本。先预留充足空间。FFmpeg 使用 `-c copy`，保留主视频及所有音轨，不重编码。片头可能回退到更早关键帧，片尾有帧时间误差，不能保证逐帧精确。裸流缺少可信的容器时基，命中时复制整个原文件。跨片事件有相同编号，各片分开保存。人工整段保留在输出清单中使用负的录像编号。

| 本机文件 | 内容 |
| --- | --- |
| `chronocam.sqlite`、`writer.sqlite` | 任务配置、源快照、检测、检查点、人工标记、输出记录及互斥锁。运行时不要移动数据库及其附属文件 |
| `report.json` | 最近一次完成的配置、处理统计、事件数和计划有效时长 |
| `manifest.csv` | 每个已识别原片的路径、时间、大小、状态、检测明细、计划区间、复核、异常、尝试次数和原位保留动作 |
| `exports/<批次>/outputs.csv` | 本次事件编号、原片及输出路径、请求区间和可读取的实际视频轨时长。实际时长未知时为空 |

上述文件均含隐私信息。不要上传或提交。ChronoCam 没有移动、改名、删除原片的命令或接口。**事件副本不能代替完整备份。** 清单不是删除授权。如另有清理需要，仅可对符合原有独立评级和范围的录像，按[冻结批次指南](batches.md)完成逐项清单复核、人工明确确认、隔离备份、SHA-256 校验和回执。不能将 ChronoCam 静止结果直接送入执行流程。

## 6. 性能与故障排查

```bash
.venv/bin/python -m surveillance.chronocam benchmark "/path/to/sample" --work data/runs/bench-01 --workers 2 --audio-db -38
.venv/bin/python -m pytest -q tests/unit/test_chronocam.py tests/integration/test_chronocam_pipeline.py
node --check app/chronocam/cam.js
```

`benchmark` 强制重测该目录全部录像，使用独立工作目录可避免覆盖原任务统计。速度为本次成功处理的录像秒数除以检测阶段实际秒数，包含工作进程启动，不包含目录枚举、最终报告、人工复核与导出。累计工作秒数含并发重叠。CPU 为系统整体采样平均，内存为每约 0.2 秒采样的进程树 RSS 之和峰值，可能重复计算共享内存。系统受限时标明仅主进程。预计剩余按本次平均每文件耗时估算，尚无完成项时留空。

本机 Apple Silicon 合成演示，6 段 640×360、12 fps、H.264 + AAC，共 72 秒。2 进程，分析 4 fps，声音阈值 -48 dBFS，前后各 3 秒，未启用 YOLO 和硬件解码。连续三轮强制重新检测，未清空系统文件缓存。中位数为实际 0.594 秒、累计 0.805 秒、121.24 倍、系统 CPU 59.0%、进程树峰值 207.7 MiB。每轮均为 3 个事件、计划 32.5 秒。短合成样本仅用于功能检查，不能推算 TB 级生产录像耗时和漏检率。

- 退出码 2 或“部分异常”时检查参数和清单错误列。先确认挂载仍为原设备，再试 `resume`。配置有误时换新工作目录，检查软件解码是否可用。
- 导出中断或源片变化时立即停止该轮。已完成的回执和可能的 `partial-` 文件保留，检查空间、原片和音视频容器后重新扫描。导出批次不支持原地续写。
- 任务意外退出后页面可能保留最后一次进度。原进程退出后执行 `resume`。如遇端口占用，改用 `--port 8789` 并访问相应地址。

## 成长精选试点（独立只读预演）

目标是优先发现孩子成长、亲子陪伴和有纪念意义的少数片段。普通运动、声音不加分。此入口仅适配双房间既有试点缓存（每组 100 条，编号 1–200），不扫描新目录，不调用剪辑或删除。需要 macOS、Swift、Apple Vision，以及本机已完成且已关闭的两组 SQLite 快照、sample.json 和 audit 多帧画册。请使用原有可信任务目录，勿对抽样库执行全目录 resume。

在项目根目录设置 WORK 为已有试点目录。首次需创建其 highlights 子目录并编译姿态提取器。

```bash
WORK=data/runs/chrono2023-200
mkdir -p "$WORK/highlights"
swiftc vision/family_pose.swift -o "$WORK/highlights/pose"
.venv/bin/python -m surveillance.chronocam.pose_cache "$WORK"
.venv/bin/python -m surveillance.chronocam.highlights "$WORK" --limit 20
```

输出为工作目录下的「成长精选.html」「成长精选.csv」。按月份、身高差与头身比例、人物靠近、疑似手部接触、相似项和异常筛选。每条推荐最高分时点前 6 秒、后 9 秒的预览范围，不跨片。相机相同且相隔不超过 10 分钟、缩小后平均灰度图差值小于 6 的片段降为相似待核。优先给各有线索月份一个名额，再按分数补足。优先复核最多 20 条，整片合计不超过样本字节数 10%，这是首轮查看预算。保留全部样本、异常保护和撤销入口，未入选不代表允许清理。

身高差、肩宽和头部比例受姿势、距离和遮挡影响。不能用它们判断年龄、身份或亲属关系。每条仅 9 帧，仍需检查独处、短暂出现和异常样本。人工标记按样本编号、路径和文件签名分批存于浏览器，退出前导出备份。升级前先在旧画册导出标记，旧版共用键中的标记不会自动套用。姿态缓存绑定图片与提取器摘要，旧缓存或输入变化时先重跑 pose_cache。快照需已关闭且无待合并的日志，编号限 1–200，--limit 限 1–20。原片链接由用户手动打开，需挂载可用。

### 抽帧试验

2023 年本机批次使用 Apple Vision，在时长的 18%、53%、89% 附近取样。仅发现弱人物证据时再查 4%、76% 附近。首轮未见人物仍可能漏过短暂出镜。已发现强线索时不再补帧，也可能遗漏同一片段中的其他互动。所有结果仅用于排序和复核。

开发依赖 requirements-dev.txt 含 PyAV，普通 scan 无需安装 PyAV。本机试验使用 PyAV 19.1 和 POSIX pread 按 MP4 索引读取 H.264 或 HEVC 关键帧。批次脚本在帧重排、索引异常等情况下回退常规读取。此路径尚未接入通用 CLI，Windows 未实测。
