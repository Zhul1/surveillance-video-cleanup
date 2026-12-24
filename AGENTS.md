# Agent 工作约定

适用于整个仓库。先看 [任务索引](INDEX.md)，按需阅读 [需求](docs/requirements.md) 和相关测试。用中文交付。区分已实现功能、规划目标和历史数据。

## 当前阶段状态

- **第一阶段（SAFE、ENG、Web 轮询与任务回收）**：已完成，通过合成数据与模拟挂载回归。
- **第二阶段（IDX、JOB、PERF）**：核心模块已实现并接入预筛与 V2.1 分析（`surveillance/index/store.py`、`surveillance/jobs/runner.py`、`surveillance/video/video_io.py`、`surveillance/analysis/intervals.py`），第二至五阶段尚未整体验收。
- **Web 界面**：近期已简化工作台布局并支持浅色/深色主题切换（`app/static/`），当前仍与 V2.1 内容分析相互独立，仅作查询与只读预演。

## 仓库结构

```text
.
├── AGENTS.md                       # Agent 工作约定与仓库边界
├── INDEX.md                        # 按任务定位代码与测试的快速索引
├── README.md                       # 环境安装、本地启动与工作流入口
├── pyproject.toml                  # pytest 等工程配置
├── requirements.txt                # 分析工具运行依赖
├── requirements-dev.txt            # 开发与测试依赖
├── app/                            # 本机 Web 服务（无 --help，直接运行即启动服务）
│   ├── server.py                   # HTTP 服务、只读查询、预演与任务调度接口
│   └── static/                     # 前端静态资源（index.html, app.js, styles.css，含主题切换）
├── surveillance/                   # 核心 Python 业务包（禁止导入时启动进程、访问 NAS 或写文件）
│   ├── analysis/                   # 视频分析与预筛
│   │   ├── analyze_v21.py          # V2.1 分级、保护规则、人物复核与报告/画册生成（支持 --index-db）
│   │   ├── prefilter_low_motion.py # 运动预筛（接入有界调度与 --index-db 增量缓存）
│   │   ├── intervals.py            # 合并重叠保护区间与时间扫描引擎（merged_intervals）
│   │   └── scan_videos.py          # 传统扫描与仅预演移动逻辑
│   ├── index/                      # 本地持久化索引与增量缓存
│   │   └── store.py                # SQLite 存储（IndexStore, VideoSnapshot, 增量规划与报告导出）
│   ├── inventory/                  # 清单抽样与时间归档计划
│   │   ├── build_pilot_sample.py   # 分层抽样生成房间与路径制表符清单
│   │   └── classify_by_timestamp.py# 按时间戳输出归档计划
│   ├── jobs/                       # 并发任务调度
│   │   └── runner.py               # 有界任务调度器（BoundedJobRunner, 检查点/暂停/停止/重试）
│   ├── review/                     # 人工复核画册与联系表
│   │   ├── build_review_gallery.py # 四星审核画册生成
│   │   ├── create_review_gallery.py# 多帧对比卡片生成
│   │   └── make_contact_sheets.py  # 联系表生成
│   ├── safety/                     # 安全边界、批次冻结与隔离恢复
│   │   ├── batch.py                # 冻结清单、隔离校验、独占执行与恢复
│   │   ├── evidence.py             # 输入与模型证据摘要校验
│   │   ├── paths.py                # 本机输出路径、挂载与越界链接校验
│   │   └── policy.py               # 保护关键词与安全策略常量
│   └── video/                      # 共享视频读取与抽帧缓存
│       └── video_io.py             # 统一抽帧、TaskFrameCache 与读帧报告
├── scripts/                        # 兼容旧入口与运维脚本
│   ├── *.py                        # 转发至 surveillance.* 的 CLI 兼容包装
│   ├── move_by_size.sh             # 按大小移动脚本（测试/预演须设 DRY_RUN=1）
│   ├── sort_into_months.sh         # 按月份归档脚本（测试/预演须设 DRY_RUN=1）
│   └── run_monthly_cleanup.sh      # 月度清理驱动（测试/预演须设 MOVE_DRY_RUN=1）
├── vision/                         # 视觉人物检测模型适配与许可
│   ├── mp_persondet.py             # MediaPipe PersonDet ONNX 适配器
│   ├── LICENSE-MediaPipe-PersonDet.txt
│   └── person_detect.swift         # macOS Apple Vision 检测源码（传统扫描路线）
├── tests/                          # 自动化测试（仅使用合成数据、临时目录与模拟挂载）
│   ├── unit/                       # 单元测试（安全规则、V2.1、批次、路径、索引、调度、抽帧/区间等）
│   └── integration/                # 集成测试（端到端审计批次、二阶段流水线、CLI 入口、Web 与 Shell）
├── docs/                           # 需求与操作指南
│   ├── requirements.md             # 需求规格、保护基线与分阶段验收状态
│   └── guides/                     # batches.md（冻结与恢复）、v21.md（V2.1 分析）、legacy.md（旧工具）
├── examples/                       # 配置示例
│   └── config.env.example          # Shell 脚本环境变量样例
└── data/                           # 本机私有数据目录（仅 README.md 受版本控制，产物/权重勿入 Git）
    └── README.md
```

## 先确定边界

1. 默认只读原片。开发、测试和目录整理只在仓库或本机临时目录中进行。历史批次、示例路径、旧清单都不构成当前授权。
2. 涉及真实素材时只在用户本次指定范围内操作。历史范围为 `/Volumes/Videos/监控视频` 与 `/Volumes/TV_Shows/监控视频`，V2.1 进一步限定到前者客厅及后者卧室。排除 `#recycle`、`@eaDir`、越界链接及未确认的挂载。不得自行扩大范围。
3. 先只读分析并提供本机报告、清单和画册。低运动、旧、小文件、检测阴性都不足以单独决定清理。人物、疑似儿童、报警、近期、上下文不全、读帧或模型异常优先保护。不要为提高候选量放宽规则。
4. 移动、重新归档、删除均需用户明确授权具体批次和动作。先预演，复核路径、重复项、数量、大小和文件变化。删除前完成本机隔离备份、逐项 SHA-256 校验及源文件复核，保留清单、回执和恢复信息。发现差异时停止该批次。使用[冻结批次](docs/guides/batches.md)工具，人工授权由操作者把关。
5. 不上传、提交或在日志中展示私有录像、缩略图、家庭路径清单、凭据和登录态。不要将归档或模型权重加入 Git。无需为代码任务遍历 data/ 或 NAS。

## 开发与验证

- 开始先看 `git status --short`，保留用户已有改动。核心 Python 逻辑写在 surveillance/，同步保持 scripts/ 旧入口兼容。不要在导入时启动进程、访问 NAS 或写文件。
- Web 使用 app/server.py 和 app/static/。server.py 没有 --help 入口，执行会启动服务。界面分析和 V2.1 当前相互独立。
- 测试只使用合成数据、临时目录及模拟挂载。不要直接运行真实移动脚本或调用写入接口。大小及月份脚本只允许预演，显式设置 `DRY_RUN=1`，月度驱动使用 `MOVE_DRY_RUN=1`。
- 按 [README](README.md) 安装环境。完整检查在项目根目录运行。

```bash
.venv/bin/python -m pytest -q
node --check app/static/app.js
sh -n scripts/move_by_size.sh
sh -n scripts/sort_into_months.sh
bash -n scripts/run_monthly_cleanup.sh
git diff --check
```

- 规则变化增加保护边界和异常测试。性能结论注明样本、并发、实际耗时与累计处理时间。新增入口、数据目录或需求状态时同步 README、索引和对应指南。
- 交付时说明改动、验证结果、未验证环节及真实文件是否变化。提交、推送、部署按用户要求分别执行。
