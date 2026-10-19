"""访问日志：JSONL + 按大小轮转。

一行一条 JSON，便于命令行 grep，也便于管理台解析。
轮转由 RotatingFileHandler 负责：当前文件写满 max_bytes 后改名为 .1，旧的依次后移，
超过 backup_count 份自动删除。
"""
from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler


def create_logger(path, max_bytes=5 * 1024 * 1024, backup_count=5):
    """创建/重建日志器；失败返回 None（调用方应降级为不记日志）。"""
    logger = logging.getLogger("zeji.access")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = RotatingFileHandler(
            path,
            maxBytes=max(1024, int(max_bytes)),
            backupCount=max(0, int(backup_count)),
            encoding="utf-8",
        )
    except OSError:
        return None

    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger


def write(logger, entry):
    if logger is None:
        return
    try:
        logger.info(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))
    except Exception:
        pass


def _tail_lines(path, count, block_size=8192):
    """从文件尾部读取最后 count 行，避免整文件读入。"""
    if count <= 0:
        return []
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            data = b""
            while size > 0 and data.count(b"\n") <= count:
                step = min(block_size, size)
                size -= step
                f.seek(size)
                data = f.read(step) + data
    except OSError:
        return []
    return data.decode("utf-8", "replace").splitlines()[-count:]


def _match(entry, keyword, path_prefix, status):
    if path_prefix and not str(entry.get("path", "")).startswith(path_prefix):
        return False

    if status:
        code = str(entry.get("status", ""))
        if status.endswith("xx"):
            if not code.startswith(status[0]):
                return False
        elif code != status:
            return False

    if keyword:
        haystack = " ".join(str(entry.get(k, "")) for k in
                            ("ip", "method", "path", "query", "event", "msg",
                             "ua", "error", "slots"))
        if keyword.lower() not in haystack.lower():
            return False

    return True


def read_entries(path, backup_count=5, limit=200, keyword="", path_prefix="", status=""):
    """读取当前日志与轮转文件，返回按时间倒序的条目。"""
    limit = max(1, min(int(limit), 500))
    files = [path] + [f"{path}.{i}" for i in range(1, max(0, int(backup_count)) + 1)]

    lines = []
    for file_path in files:
        if os.path.exists(file_path):
            lines.extend(_tail_lines(file_path, limit * 2))

    entries = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and _match(entry, keyword, path_prefix, status):
            entries.append(entry)

    entries.sort(key=lambda item: str(item.get("ts", "")), reverse=True)
    return entries[:limit]


def describe(path, backup_count=5):
    """日志文件现状，供管理台展示。"""
    files = []
    total = 0
    for index in range(0, max(0, int(backup_count)) + 1):
        file_path = path if index == 0 else f"{path}.{index}"
        if not os.path.exists(file_path):
            continue
        size = os.path.getsize(file_path)
        total += size
        files.append({"name": os.path.basename(file_path), "size": size})
    return {"file": path, "files": files, "total_bytes": total}
