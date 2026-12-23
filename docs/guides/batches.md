# 本机冻结批次、隔离与恢复

仅用于明确获准的家庭录像批次。现阶段移动和删除均限 V2.1 复核合格的五星录像，移动只允许在同一摄像头根下保留文件名、移至已存在的目录。旧工具不能用于绕过保护。若挂载、证据或授权不完整，请留在人工复核阶段。

## 1. 核对后冻结

从仓库根目录运行。先用 `.venv/bin/python -m surveillance.safety.batch --help` 查看入口。把选择结果保存成本机私有 JSON 数组。每个删除条目只有 `src`，移动条目必须有 `src` 和 `dst`，均使用录像的完整绝对路径。不要混入其他文件、链接、重复项或跨摄像头条目。下列仅说明格式，示例路径不可用于真实任务。

```json
[{"src": "/example/room/file.mp4", "dst": "/example/room/archive/file.mp4"}]
```

准备好本轮完整的 v21-analysis.csv 及同目录的 run-manifest.json。示例在本机创建一个全新的冻结目录，读取原片并计算摘要，不修改原片。

```bash
.venv/bin/python -m surveillance.safety.batch freeze \
  --action move --selection data/runs/REVIEW/selected.json \
  --audit data/runs/REVIEW/v21-analysis.csv --out data/runs/NEW-BATCH
```

删除批次用 `--action delete` 和仅有 src 的清单。查看 manifest.json，逐项复核动作、源和目标、挂载、范围、数量、文件身份、摘要及审计依据。保留打印的 SHA-256。每个批次带独立随机编号，同样的选择再次冻结也需要新授权。

## 2. 单独授权执行

**只有用户明确批准这份清单、操作、范围和数量后，才可以执行。** 人工确认不可由脚本自动串接。命令行确认依赖受信任的本机操作者和私有工作区，摘要用于核对清单，不提供独立用户身份认证。请勿使用他人构造的清单，勿让其他程序同时更改目录、原片或本机批次文件。

执行入口为 `python -m surveillance.safety.batch execute`。四项参数缺一不可。

| 参数 | 来源 |
| --- | --- |
| `--batch` | 原冻结目录，保持原位置 |
| `--sha256` | 已经核对并获准的冻结清单摘要 |
| `--approve-action` | 明确授权的 move、delete 或 restore |
| `--approve-count` | 用户确认的确切文件数 |

第一次进入执行阶段即独占创建 receipt.jsonl，后续执行拒绝复用。停止后请先核实现场，禁止删除、编辑或覆盖回执后重试。若需重新操作，须重新分析并另行冻结和授权。移动依赖 macOS 的独占重命名，平台或共享不支持时停止。删除先检查本机可用容量、复制全批至冻结目录下的 isolated-序号.bin、逐文件 SHA-256 校验，再复核证据及原片。占用的隔离空间需要保留，不自动清理。

## 3. 核查回执与恢复

记录按 manifest.json 的 rows 从 0 编号。started 表示本次授权已使用，isolated 表示副本已校验，pending 表示已准备变更、结果仍待核实，done 表示该项已完成复核，未出现 pending 的条目尚未执行。complete 表示整批余量复核通过。stopped 或缺少 complete 时必须保留全部现场，逐项核对，不假定批次具备原子回滚能力。

```bash
.venv/bin/python -m surveillance.safety.batch recover \
  --batch data/runs/NEW-BATCH --sha256 ORIGINAL_APPROVED_DIGEST \
  --out data/runs/NEW-RECOVERY
```

recover 只冻结一个新恢复计划。它核对原清单和执行记录，仅纳入已变更且原位置空缺的条目。删除恢复从本机隔离副本复制，移动恢复反向移动。若文件已存在、父目录缺失、挂载或副本发生变化，先人工核实。复核新清单后另行取得恢复授权，再使用 execute 的四个参数，指定新目录、新摘要、restore 以及实际恢复数量。恢复不会删除隔离副本。中断后已成功恢复的同名目标会阻止重复恢复，需人工核对。
