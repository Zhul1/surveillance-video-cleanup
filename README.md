# 家庭监控录像管理

项目用于盘点录像、查找值得保留的家庭事件、生成候选画册，供人工复核。**低运动、小文件、时间久都不能单独说明录像没有价值。**

| 想做什么 | 从这里开始 |
| --- | --- |
| 查看产品目标、风险与验收条件 | [需求文档](docs/requirements.md) |
| 运行只读内容分析 | [V2.1 指南](docs/guides/v21.md) |
| 了解授权、隔离与恢复 | [冻结批次与恢复](docs/guides/batches.md) |
| 查看 Web 和原有脚本参数 | [传统工具说明](docs/guides/legacy.md) |
| 查找代码或交给 Agent 接手 | [AGENTS.md](AGENTS.md) · [代码与任务索引](INDEX.md) |
| 找回历史文件、了解迁移路径 | [本地数据说明](data/README.md) |

## 本地启动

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
