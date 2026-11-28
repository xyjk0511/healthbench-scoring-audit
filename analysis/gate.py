"""真实数据入口门禁（默认拒绝）。

合成模式不经过本门禁；真实数据运行必须同时满足：
1. SEAL_RECORD_FILE 与 RELEASE_RECORD_FILE 均存在；
2. 两个文件各自含 PREREG、代码目录（仅受控源文件）、输入清单三个条目的 SHA-256；
3. 三项摘要与磁盘当前文件一致。
否则拒绝运行，不做更复杂的防篡改设计。
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import json
from pathlib import Path

import spec


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_tracked_source(base: Path, file_path: Path) -> bool:
    """仅纳入受控源文件（*.py、templates/*、input_schema.json），
    排除 __pycache__、*.pyc、缓存与测试输出文件。"""
    rel = file_path.relative_to(base)
    parts = rel.parts
    if any(part in spec.CODE_EXCLUDED_DIRS or part.startswith(".") for part in parts):
        return False
    if file_path.suffix in (".pyc", ".pyo"):
        return False
    if file_path.suffix in spec.CODE_SOURCE_SUFFIXES:
        return True
    if len(parts) == 1 and parts[0] in spec.CODE_INCLUDED_ROOT_FILES:
        return True
    if len(parts) >= 2 and parts[0] in spec.CODE_INCLUDED_SUBDIRS:
        return True
    return False


def sha256_tree(path: Path) -> str:
    """目录内受控源文件按 POSIX 相对路径排序后拼接的 SHA-256。"""
    h = hashlib.sha256()
    files = sorted(
        (p for p in path.rglob("*") if p.is_file() and _is_tracked_source(path, p)),
        key=lambda p: p.relative_to(path).as_posix(),
    )
    for p in files:
        h.update(p.relative_to(path).as_posix().encode("utf8"))
        h.update(sha256_file(p).encode("utf8"))
    return h.hexdigest()


def _entry_digest(root: Path, name: str) -> str:
    p = root / name
    if p.is_dir():
        return sha256_tree(p)
    return sha256_file(p)


def check_gate(root: Path) -> dict:
    """返回 {allowed: bool, reasons: [...]}。默认拒绝。"""
    reasons = []
    seal_path = root / spec.SEAL_RECORD_FILE
    rel_path = root / spec.RELEASE_RECORD_FILE
    if not seal_path.exists():
        reasons.append(f"缺封存记录文件: {spec.SEAL_RECORD_FILE}")
    if not rel_path.exists():
        reasons.append(f"缺作者放行记录文件: {spec.RELEASE_RECORD_FILE}")
    if reasons:
        return dict(allowed=False, reasons=reasons)

    try:
        seal = json.loads(seal_path.read_text(encoding="utf8"))
        rel = json.loads(rel_path.read_text(encoding="utf8"))
    except Exception as e:
        return dict(allowed=False, reasons=[f"记录文件解析失败: {e}"])

    # 两份记录须各自含三个必需条目的 sha256
    for tag, rec in (("seal", seal), ("release", rel)):
        for name in spec.REQUIRED_MANIFEST_FILES:
            if name not in rec.get("sha256", {}):
                reasons.append(f"{tag} 记录缺 {name} 的 sha256")

    # 两份记录一致
    if reasons == [] and seal.get("sha256") != rel.get("sha256"):
        reasons.append("封存记录与放行记录的 sha256 表不一致")

    # 与磁盘当前值核对
    if reasons == []:
        for name in spec.REQUIRED_MANIFEST_FILES:
            p = root / name
            if not p.exists():
                reasons.append(f"磁盘缺文件: {name}")
                continue
            actual = _entry_digest(root, name)
            want = seal["sha256"].get(name)
            if actual != want:
                reasons.append(f"{name} 摘要与封存记录不一致")

    return dict(allowed=len(reasons) == 0, reasons=reasons,
                manifest_sha256=seal.get("sha256", {}))
