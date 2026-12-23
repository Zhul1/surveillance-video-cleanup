# 本地数据与迁移对照

本目录除本说明外由 Git 忽略。新克隆不会带入历史资料。建议用 `data/runs/<批次号>/` 保存新一轮清单、报告和本地画册，`data/models/` 存放本地模型。按需创建目录，命令行需显式指定输入输出。

| 旧根目录名称 | 新父目录，原名保留 |
| --- | --- |
| date-classification-* | archive/inventory/2026-08-02/ |
| nas-cleanup-* | archive/operations/2026-07-31/ |
| nas-restore-* | archive/operations/2026-08-01/ |
| pilot-1000-* | archive/pilots/1000/ |
| pilot-10000-* | archive/pilots/10000/ |
| pilot-smoke-* | archive/pilots/smoke/ |
| tmp-ui-test/ | archive/ui/ |

迁移清单 `data/archive/migration.json` 仅保存在此次操作的本机工作区。每条记录包含仓库相对路径 old、new 和迁移前 sha256。原始历史报告中的路径和时间原样保留，定位本地文件请按上表或清单换算。外部工具若引用了旧路径需相应更新。历史清单不得直接用于新操作。

在仓库根目录执行以下只读校验。只检查本机归档，不跟随指向目录外的链接。

```bash
.venv/bin/python - <<'PY'
from pathlib import Path
import hashlib, json
base = Path("data/archive")
assert not base.parent.is_symlink() and not base.is_symlink()
base = base.resolve(strict=True)
manifest = base / "migration.json"
assert not manifest.is_symlink()
rows = json.loads(manifest.read_text())
for row in rows:
    path = Path(row["new"]).resolve(strict=True)
    assert path.is_relative_to(base)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"], path
print(len(rows), "个文件校验通过")
PY
```
