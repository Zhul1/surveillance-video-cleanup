"""One-use local manifests for reviewed files. Only execute mutates recordings."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import secrets
import shutil
import stat
import unicodedata
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from surveillance.safety.paths import (
    local_file, mount_identity, new_output_dir, open_binary_output, open_output, source_file, source_root,
)


RENAME_EXCL = 0x00000004  # macOS renameatx_np


def _check(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def _fingerprint(path: Path) -> dict:
    """Do not follow links or accept a file changing during hashing."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fp:
        before = os.fstat(fp.fileno())
        _check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, "需要无硬链接的普通文件")
        digest = hashlib.file_digest(fp, "sha256").hexdigest()
        after = path.lstat()
        keys = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        _check(all(getattr(before, k) == getattr(after, k) for k in keys), "读取期间文件发生变化")
        return {"sha256": digest, **{k: getattr(before, k) for k in keys}}


def _hash(path: Path) -> str:
    return _fingerprint(local_file(path))["sha256"]


def _record(fp, **data) -> None:
    data["time"] = datetime.now(timezone.utc).isoformat()
    fp.write(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")
    fp.flush()
    os.fsync(fp.fileno())


def _sync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _copy(src: Path, dst: Path, digest: str, *, src_fd=None, dst_fd=None) -> None:
    source = src if src_fd is None else src.name
    target = dst if dst_fd is None else dst.name
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=src_fd), "rb") as inp:
        output = (open_binary_output(dst) if dst_fd is None
                  else os.fdopen(os.open(target, flags, 0o600, dir_fd=dst_fd), "wb"))
        with output as out:
            shutil.copyfileobj(inp, out)
            out.flush()
            os.fsync(out.fileno())
    _check(_fingerprint(dst)["sha256"] == digest, "副本校验失败")


def _missing(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def _target(path: Path, root: Path) -> None:
    _check(path.is_absolute(), "目标需要绝对路径")
    _check(source_root(path) == root, "目标越界")
    _check(path.parent.is_dir() and _missing(path), "目标目录不存在或文件冲突")


def _audit(audit: Path) -> dict:
    return {"path": str(audit), "csv": _hash(audit), "run": _hash(audit.with_name("run-manifest.json"))}


def _validate_audit(record: dict, paths: list[Path]) -> None:
    from surveillance.safety.evidence import validate_evidence

    audit = Path(record["path"])
    _check(_audit(audit) == record, "审计证据发生变化")
    validate_evidence(audit, paths)
    _check(_audit(audit) == record, "复核期间审计证据发生变化")


def _row(src: Path, dst: Path | None, root: Path, *, local: bool = False) -> dict:
    if local:
        src = local_file(src)
    else:
        src = source_file(src)
        _check(source_root(src) == root, "混入其他摄像头路径")
    if dst is not None:
        _target(dst, root)
    return {"src": str(src), "dst": str(dst) if dst else None, "identity": _fingerprint(src),
            "source_parent": _directory_id(src.parent.lstat()),
            "target_parent": _directory_id(dst.parent.lstat()) if dst else None}


def _unique(rows: list[dict]) -> None:
    for key in ("src", "dst"):
        paths = [unicodedata.normalize("NFC", row[key]).casefold() for row in rows if row[key]]
        _check(len(paths) == len(set(paths)), "存在重复路径")
    identities = {(r["identity"]["st_dev"], r["identity"]["st_ino"]) for r in rows}
    _check(len(identities) == len(rows), "存在重复文件")


def _write(out: Path, root: Path, action: str, rows: list[dict], **extra) -> str:
    _unique(rows)
    directory = new_output_dir(out)
    path = directory / "manifest.json"
    with open_output(path) as fp:
        _record(fp, version=1, action=action, nonce=secrets.token_hex(16),
                root=str(root), mount=mount_identity(root), directory=str(directory), count=len(rows), rows=rows, **extra)
    _sync_dir(directory)
    return _hash(path)


def freeze(action: str, selection: Path, audit: Path, out: Path) -> str:
    """Read only the specified selection. Never derive permission from a rating."""
    _check(action in {"delete", "move"}, "未知操作")
    items = json.loads(local_file(selection).read_text(encoding="utf-8"))
    _check(isinstance(items, list) and bool(items), "需要非空清单")
    keys = {"src", "dst"} if action == "move" else {"src"}
    _check(all(isinstance(item, dict) and set(item) == keys for item in items), "清单字段不匹配")
    _check(all(Path(item["src"]).is_absolute() for item in items), "源需要绝对路径")
    root = source_root(Path(items[0]["src"]))
    rows = []
    for item in items:
        src = Path(item["src"])
        dst = Path(item["dst"]) if action == "move" else None
        _check(dst is None or dst.name == src.name, "整理只能保留文件名")
        rows.append(_row(src, dst, root))
    _unique(rows)
    evidence = _audit(local_file(audit))
    _validate_audit(evidence, [Path(r["src"]) for r in rows])
    return _write(out, root, action, rows, audit=evidence)


def _load(directory: Path, digest: str) -> dict:
    path = local_file(directory / "manifest.json")
    payload = path.read_bytes()
    _check(hashlib.sha256(payload).hexdigest() == digest, "冻结清单摘要不匹配")
    plan = json.loads(payload)
    _check(plan["version"] == 1 and plan["directory"] == str(path.parent), "清单版本或位置不匹配")
    _check(plan["count"] == len(plan["rows"]) > 0, "数量不匹配")
    _unique(plan["rows"])
    root = source_root(Path(plan["root"]))
    _check(str(root) == plan["root"] and mount_identity(root) == plan["mount"], "挂载身份变化")
    return plan


def _backup(directory: Path, i: int) -> Path:
    return directory / f"isolated-{i:08d}.bin"


def _recover_rows(directory: Path, digest: str) -> tuple[Path, list[dict]]:
    plan = _load(directory, digest)
    _check(plan["action"] in {"delete", "move"}, "只能恢复原始移动或删除批次")
    root = Path(plan["root"])
    lines = local_file(directory / "receipt.jsonl").read_bytes().splitlines(keepends=True)
    events = [json.loads(line) for line in lines if line.endswith(b"\n")]
    _check(bool(events) and events[0]["digest"] == digest, "缺少匹配的执行回执")
    started = {event["index"] for event in events if event["state"] == "pending"}
    done = {event["index"] for event in events if event["state"] == "done"}
    rows = []
    for i in sorted(started):
        row = plan["rows"][i]
        dst = Path(row["src"])
        _check(source_root(dst) == root, "原路径越界")
        if i not in done and not _missing(dst):
            _check(_fingerprint(source_file(dst)) == row["identity"], "待核实项在原位置发生变化")
            continue
        local = plan["action"] == "delete"
        src = _backup(directory, i) if local else Path(row["dst"])
        restored = _row(src, dst, root, local=local)
        _check(restored["identity"]["sha256"] == row["identity"]["sha256"], "恢复源内容不匹配")
        rows.append(restored)
    _check(bool(rows), "无可恢复项")
    return root, rows


def recover(directory: Path, digest: str, out: Path) -> str:
    """Only freeze a recovery plan. A second independent approval is required."""
    original = local_file(directory / "manifest.json").parent
    root, rows = _recover_rows(original, digest)
    return _write(out, root, "restore", rows, original=str(original), original_digest=digest)


def _verify(row: dict, root: Path, local: bool) -> None:
    dst = Path(row["dst"]) if row["dst"] else None
    _check(_row(Path(row["src"]), dst, root, local=local) == row, "源文件与冻结快照不一致")


def _directory_id(info: os.stat_result) -> list[int]:
    _check(stat.S_ISDIR(info.st_mode), "父目录异常")
    return [info.st_dev, info.st_ino]


def _pin_parent(stack: ExitStack, path: Path, expected: list[int]) -> int:
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    stack.callback(os.close, fd)
    _check(_directory_id(os.fstat(fd)) == expected, "父目录已被替换")
    return fd


def _rename_exclusive(src_fd: int, src: str, dst_fd: int, dst: str) -> None:
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameatx_np
    except AttributeError as exc:
        raise RuntimeError("系统不支持独占移动") from exc
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(src_fd, os.fsencode(src), dst_fd, os.fsencode(dst), RENAME_EXCL):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def _apply_one(fp, plan: dict, index: int, local: bool) -> None:
    row = plan["rows"][index]
    action, root = plan["action"], Path(plan["root"])
    src = Path(row["src"])
    dst = Path(row["dst"]) if row["dst"] else None
    identity = row["identity"]
    with ExitStack() as stack:
        src_fd = _pin_parent(stack, src, row["source_parent"])
        dst_fd = _pin_parent(stack, dst, row["target_parent"]) if dst else None
        _record(fp, state="pending", index=index)
        # Recheck AFTER durable intent. Use descriptors pinned before that wait.
        if action != "restore":
            from surveillance.safety.evidence import check_manual_keep
            audit = Path(plan["audit"]["path"])
            _check(_audit(audit) == plan["audit"], "操作前审计发生变化")
            check_manual_keep(audit, [src])
        if action == "delete":
            backup = _backup(Path(plan["directory"]), index)
            _check(_hash(backup) == identity["sha256"], "隔离副本已经变化")
        _verify(row, root, local)
        _check(mount_identity(root) == plan["mount"], "挂载身份变化")
        current = os.stat(src.name, dir_fd=src_fd, follow_symlinks=False)
        _check(all(getattr(current, key) == value for key, value in identity.items()
                   if key != "sha256"), "最终文件身份校验失败")
        if action == "delete":
            os.unlink(src.name, dir_fd=src_fd)
        else:
            if local:
                _copy(src, dst, identity["sha256"], src_fd=src_fd, dst_fd=dst_fd)
            else:
                _rename_exclusive(src_fd, src.name, dst_fd, dst.name)
            _check(_fingerprint(source_file(dst))["sha256"] == identity["sha256"], "目标复核失败")
        if not local:
            _check(source_root(src) == root and _missing(src), "源位置复核失败")
        _record(fp, state="done", index=index)


def execute(directory: Path, action: str, count: int, digest: str) -> None:
    """Consume one explicit approval. Failed or interrupted batches cannot replay."""
    plan = _load(directory, digest)
    _check(action in {"delete", "move", "restore"} and action == plan["action"]
           and count == plan["count"], "授权动作或数量不匹配")
    directory = Path(plan["directory"])
    root = Path(plan["root"])
    rows = plan["rows"]
    # Exclusive creation serializes competing invocations and consumes this approval.
    with open_output(directory / "receipt.jsonl") as fp:
        _record(fp, state="started", digest=digest, action=action, count=count)
        _sync_dir(directory)
        try:
            local = False
            if action == "restore":
                origin = Path(plan["original"])
                old_root, old_rows = _recover_rows(origin, plan["original_digest"])
                _check(old_root == root and old_rows == rows, "恢复清单不匹配")
                local = _load(origin, plan["original_digest"])["action"] == "delete"
            else:
                for row in rows:
                    _check((action == "delete") == (row["dst"] is None), "目标与动作不匹配")
                    if action == "move":
                        _check(Path(row["src"]).name == Path(row["dst"]).name, "文件名不匹配")
                _validate_audit(plan["audit"], [Path(r["src"]) for r in rows])
            for row in rows:
                _verify(row, root, local)
            if action == "delete":
                required = sum(r["identity"]["st_size"] for r in rows)
                _check(shutil.disk_usage(directory).free >= required, "本机隔离空间不足")
                for i, row in enumerate(rows):
                    _copy(source_file(Path(row["src"])), _backup(directory, i), row["identity"]["sha256"])
                    _record(fp, state="isolated", index=i)
                _sync_dir(directory)
                for i, row in enumerate(rows):
                    _verify(row, root, local)
                    _check(_hash(_backup(directory, i)) == row["identity"]["sha256"], "隔离全批复核失败")
                _validate_audit(plan["audit"], [Path(r["src"]) for r in rows])
            for i in range(count):
                _apply_one(fp, plan, i, local)
            _check(mount_identity(root) == plan["mount"], "挂载身份变化")
            for row in rows:
                if not local:
                    src = Path(row["src"])
                    _check(source_root(src) == root and _missing(src), "余量复核失败")
                if row["dst"]:
                    dst = source_file(Path(row["dst"]))
                    _check(_fingerprint(dst)["sha256"] == row["identity"]["sha256"], "目标余量复核失败")
            _record(fp, state="complete", remaining=0)
        except BaseException as exc:
            _record(fp, state="stopped", error=type(exc).__name__)
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_cmd = commands.add_parser("freeze", allow_abbrev=False)
    freeze_cmd.add_argument("--action", choices=("move", "delete"), required=True)
    freeze_cmd.add_argument("--selection", type=Path, required=True)
    freeze_cmd.add_argument("--audit", type=Path, required=True)
    freeze_cmd.add_argument("--out", type=Path, required=True)
    recover_cmd = commands.add_parser("recover", allow_abbrev=False)
    recover_cmd.add_argument("--out", type=Path, required=True)
    run = commands.add_parser("execute", allow_abbrev=False)
    for cmd in (run, recover_cmd):
        cmd.add_argument("--batch", type=Path, required=True)
        cmd.add_argument("--sha256", required=True)
    run.add_argument("--approve-action", choices=("delete", "move", "restore"), required=True)
    run.add_argument("--approve-count", type=int, required=True)
    args = parser.parse_args()
    try:
        if args.command == "execute":
            execute(args.batch, args.approve_action, args.approve_count, args.sha256)
            print("执行及逐项复核完成")
        else:
            if args.command == "freeze":
                digest = freeze(args.action, args.selection, args.audit, args.out)
            else:
                digest = recover(args.batch, args.sha256, args.out)
            print(f"仅冻结，未修改原片。manifest_sha256={digest}")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"操作拒绝或中断，请检查本地清单与回执。{reason}\n")


if __name__ == "__main__":
    main()
