# ChronoCam · 本地家庭录像整理

[架构更新方案](docs/architecture-proposal.md) · 讨论稿，尚未实施。

[成长精选试点](docs/guides/chronocam.md#成长精选试点独立只读预演)可基于现有双房间画册生成按月份排列的家庭回忆候选，只用于复核。

从指定的米家录像目录提取事件副本，支持本机磁盘、已挂载 NAS 和外接硬盘。原片始终只读，扫描默认 Dry Run。所有检测、复核和导出均在本地完成。**未检测到运动仍可能有静止的人、宠物或重要声音。**

## 当前可用入口

| 要做的事 | 入口 | 产物和限制 |
| --- | --- | --- |
| 找到并回看事件 | [ChronoCam](docs/guides/chronocam.md) · 8788 | 本机标记、独立导出副本。成长精选限既有试点快照 |
| 在群晖离线初筛 | [NAS 1.1](docs/guides/nas.md) | 单摄像头，每次单任务。输出到独立工作目录，需手动导出标注 |
| 查文件和预演归档 | [传统工作台](docs/guides/legacy.md) · 8765 | 搜索、预览及导出核对清单 |
| 评估清理候选 | [V2.1](docs/guides/v21.md) · 命令行 | 需要完整邻片和独立复核，文件操作另行冻结并授权 |

[进度与验收范围](docs/requirements.md) · [本轮代码审查与验证](docs/review-2026-12-28.md)。原五阶段计划完成第一阶段，第二阶段已有核心实现。上表各入口的任务库与人工决定尚未统一。

## 快速体验 ChronoCam

准备 Python 3.11+、FFmpeg 和 ffprobe。安装脚本会创建或复用项目的 `.venv`，检查媒体工具并安装 Python 依赖。演示脚本在系统临时目录生成 6 段合成录像，需要带 libx264 和 AAC 的 FFmpeg，不读取真实录像。

macOS Apple Silicon 在项目根目录运行以下命令。

```bash
# 缺少 FFmpeg 且已安装 Homebrew 时先运行 brew install ffmpeg
python3 scripts/install_chronocam.py --dev
.venv/bin/python scripts/chronocam_demo.py
```

Windows AMD x64 使用 PowerShell。先将 FFmpeg 的 bin 目录加入 PATH。

```powershell
py -3 scripts/install_chronocam.py --dev
.venv\Scripts\python.exe scripts\chronocam_demo.py
```

访问 [ChronoCam](http://127.0.0.1:8788/)，端口已占用时为演示命令加 `--port 8789`。按 Ctrl+C 停止服务。正式使用前阅读[完整操作指南](docs/guides/chronocam.md)，先选一小段明确授权的录像目录。示例路径请换成自己的。

```bash
.venv/bin/python -m surveillance.chronocam scan "/path/to/camera" --work data/runs/cam-01 --dry-run
.venv/bin/python -m surveillance.chronocam serve --work data/runs/cam-01
# 复核后如需事件副本，在另一终端执行
.venv/bin/python -m surveillance.chronocam export --work data/runs/cam-01
```

`scan`、`resume`、`benchmark` 只写本机索引与报告。`export` 使用 FFmpeg 复制音视频流，跨文件事件共用编号，分别保存。ChronoCam 不提供删除入口，报告不能直接用于删除。当前已在 Apple Silicon 上验证合成样本，Windows、生产 NAS、TB 级吞吐和真实 YOLO 权重仍需实测。

## 原有家庭监控录像管理工具

项目用于盘点录像、查找值得保留的家庭事件、生成候选画册，供人工复核。**低运动、小文件、时间久都不能单独说明录像没有价值。**

| 想做什么 | 从这里开始 |
| --- | --- |
| 查看产品目标、风险与验收条件 | [需求文档](docs/requirements.md) |
| 运行只读内容分析 | [V2.1 指南](docs/guides/v21.md) |
| 了解授权、隔离与恢复 | [冻结批次与恢复](docs/guides/batches.md) |
| 查看 Web 和原有脚本参数 | [传统工具说明](docs/guides/legacy.md) |
| 查找代码或交给 Agent 接手 | [AGENTS.md](AGENTS.md) · [代码与任务索引](INDEX.md) |
| 找回历史文件、了解迁移路径 | [本地数据说明](data/README.md) |

## 启动传统工作台

在仓库根目录运行。建议使用 Python 3.11 以上，本机验证环境为 Python 3.14。已有虚拟环境时跳过创建步骤。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python app/server.py
```

浏览器打开 [本机界面](http://127.0.0.1:8765)。端口占用时按终端显示的地址访问。按 Ctrl+C 停止。Web 基础功能只需 Python 标准库，首尾帧分析另需 ffmpeg 和 ffprobe。仅使用分析工具可安装 requirements.txt。Apple Vision 检测器需在 macOS 编译，MediaPipe ONNX 权重另行准备。

## 选择工作流程

**家庭录像审核**优先使用 V2.1。先生成清单，再运行运动预筛、内容分析和人工复核。下列命令只查看参数，不读取录像。

```bash
.venv/bin/python -m surveillance.inventory.build_pilot_sample --help
.venv/bin/python -m surveillance.analysis.prefilter_low_motion --help
.venv/bin/python -m surveillance.analysis.analyze_v21 --help
.venv/bin/python -m surveillance.review.build_review_gallery --help
```

**第一阶段安全加固已完成。** Web 和旧脚本只做查询与预演，尚未整合 V2.1 内容分析。原 Web 查询字段与旧命令的行为变化见[迁移说明](docs/guides/legacy.md)。真实文件操作只在独立的[批次工具](docs/guides/batches.md)执行，必须明确授权清单、动作和数量。请勿直接使用历史样本。

**运行边界**包括 macOS 本机系统数据卷、两路经校验的 SMB 房间和受信任的本机操作者。分析覆盖以本次提交的主表和邻片表为准。候选窗口有缺口、模型未通过校验或已有保护信号时不能执行。测试用合成数据，不需要 NAS 或模型权重。完整前端轮询回归需要 Node.js。

## 目录约定

- `surveillance/` 存放 Python 业务实现，按清单、抽帧、分析、画册和操作安全分包。
- `app/` 存放本机 Web 服务和静态资源，`scripts/` 保留原命令和 Shell 工具。
- `vision/` 存放模型适配器、许可证和 Swift 源码，`examples/` 存放示例配置。
- `tests/` 分为单元和集成测试，`docs/` 存放需求与使用指南。
- `data/` 存放本机私有数据，仅目录说明受版本控制。脚本仍按显式参数写入，请为每轮任务指定新的输出目录。

2023 年只读分析试验采用三帧初筛、弱人物线索补两帧。适用条件和限制见[抽帧试验](docs/guides/chronocam.md#抽帧试验)。

## 群晖 NAS 独立分析

[离线安装、合成测试、只读运行与恢复](docs/guides/nas.md)。使用独立 Linux x86_64 容器和 MediaPipe 人物线索，默认不启动网络服务。

NAS 1.1 将人物提示分为优先和弱线索两组。打开离线报告可筛选缩略图并导出人工标注，关闭前请先导出。安装包及复核方法见 [NAS 操作指南](docs/guides/nas.md#11-复核排序)。

V2.1 读取失败的片段只作保护，支持用 FFprobe 核实排除区间，见 [保护范围](docs/guides/v21.md#异常片段的保护范围)。
