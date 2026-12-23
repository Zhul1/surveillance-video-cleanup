# Agent 任务索引

先读 [操作边界](AGENTS.md)。按下表定位实现和测试，避免扫描私有数据。需求编号对应 [升级需求](docs/requirements.md)，表中列出的是当前代码入口。第一阶段已完成。跨批次保护依赖显式上下文表，SQLite 和全库自动发现仍在规划中。

| 任务 | 先读 | 关键位置与验证 |
| --- | --- | --- |
| 了解现状、启动服务 | [README](README.md) · [旧工具](docs/guides/legacy.md) | [Web 后端](app/server.py) 的 create_server、main |
| 清单与时间整理 IDX | [分层抽样](surveillance/inventory/build_pilot_sample.py) · [时间归档](surveillance/inventory/classify_by_timestamp.py) | sample_scope、scan_scope、write_plan。只输出归档计划 |
| 抽帧与运动 PERF、JOB | [共享抽帧](surveillance/video/video_io.py) · [运动预筛](surveillance/analysis/prefilter_low_motion.py) · [任务调度](surveillance/jobs/runner.py) · [区间引擎](surveillance/analysis/intervals.py) | sample_positions、sample_frames_with_report、TaskFrameCache、BoundedJobRunner、merged_intervals |
| 本地索引与缓存 IDX | [SQLite 索引](surveillance/index/store.py) | IndexStore、VideoSnapshot、plan_incremental、export_reports · [索引测试](tests/unit/test_index_store.py) |
| 评级与保护 SAFE、EVT | [V2.1 指南](docs/guides/v21.md) · [分析器](surveillance/analysis/analyze_v21.py) | base_result、apply_event_buffers、apply_time_clusters、restrict_five_star_to_privacy_occlusion · [评级测试](tests/unit/test_analyze_v21.py) |
| 人物复核 AI | [模型适配器](vision/mp_persondet.py) · [许可](vision/LICENSE-MediaPipe-PersonDet.txt) · [Apple Vision](vision/person_detect.swift) | 分析器中的 deep_person_worker、apply_deep_person_result。Swift 属于传统扫描路线 |
| 审核 REV | [四星画册](surveillance/review/build_review_gallery.py) · [多帧卡片](surveillance/review/create_review_gallery.py) · [联系表](surveillance/review/make_contact_sheets.py) | 五星画册由分析器 write_gallery 生成。四星工具默认预期 616 条，按实际批次核对 |
| Web 任务与操作 WEB、SAFE | [服务](app/server.py) · [交互](app/static/app.js) · [页面](app/static/index.html) · [样式](app/static/styles.css) | build_entry、run_analyze_job、organize_folder、delete_selected · [服务测试](tests/integration/test_server.py) |
| 传统扫描和移动 | [扫描器](surveillance/analysis/scan_videos.py) · [扫描测试](tests/unit/test_scan_videos.py) | scan_one、move_candidates_to_trash。后者仅预演，禁止用旧结果执行 |
| 操作安全 SAFE-04/05 | [批次](surveillance/safety/batch.py) · [证据](surveillance/safety/evidence.py) · [指南](docs/guides/batches.md) | freeze、execute、recover、validate_evidence · [全链路测试](tests/integration/test_audit_batch.py) |
| 输出边界和保护 SAFE-06 | [路径](surveillance/safety/paths.py) · [关键词](surveillance/safety/policy.py) | source_root、source_file、local_path、new_output_dir、open_output · [路径测试](tests/unit/test_paths.py) |
| Shell 操作 | [按大小移动](scripts/move_by_size.sh) · [月份整理](scripts/sort_into_months.sh) · [月度驱动](scripts/run_monthly_cleanup.sh) | [集成测试](tests/integration/) · [配置样例](examples/config.env.example) |
| 依赖及入口 ENG | [运行依赖](requirements.txt) · [开发依赖](requirements-dev.txt) · [测试配置](pyproject.toml) | [入口兼容测试](tests/integration/test_entrypoints.py) |
| 本机历史审计 | [归档对照与校验](data/README.md) | 需要时只读对应批次。历史证据不代表当前状态 |

## 数据流与迁移

1. build_pilot_sample 生成房间标签和路径组成的制表符清单。prefilter_low_motion 生成预筛 CSV。
2. analyze_v21 从预筛表生成完整审计表、候选表、报告、清单和可选画册。默认预期 10,000 条，两房间均分。已有分析表可作为二次复核输入。
3. build_review_gallery 从审计表读取四星行。人工审核和实际操作独立。传统 Web 和 scan_videos 的结果不可直接替代 V2.1 审计表。

旧 `scripts/<名称>.py` 仍可调用。业务实现为上表中同名模块，包调用格式为 `python -m surveillance.<分包>.<名称>`。video_io 仅供导入。旧 `V21.md` 已迁至 [指南](docs/guides/v21.md)，原 README 中的详细参数迁至 [旧工具说明](docs/guides/legacy.md)。原 tests/test_*.py 分入 [单元](tests/unit/) 与 [集成](tests/integration/) 两组。

## 接手时的优先事项

第一阶段回归见需求文档的验收记录。下一阶段先实现 IDX、JOB、PERF。保留缺证据禁止执行、冻结清单只用一次、真实操作单独授权等约束。不得用真实 NAS 做自动化写入测试。
