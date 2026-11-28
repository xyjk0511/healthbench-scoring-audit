"""正式分支输入核对与装配（PREREG §3.1①、结构核对、input_schema.json 映射读取）。

执行顺序：
1. 门禁放行后核对 INPUT_MANIFEST.sha256 中每个输入文件的字节数与 SHA-256；
2. 结构核对：只读每个输入文件前若干行的键名与值类型，与 input_schema.json 逐项比对，
   不符即立即停止并返回失败状态，不做任何业务装配或计算；
3. 仅通过 input_schema.json 映射取字段，建字典前检测全部主键重复并送入正式管线。
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import io
import json
from json.decoder import scanstring as _json_scanstring
import math
import zipfile
from pathlib import Path
from typing import Iterable

import gate
import pipeline as pl
import spec

REQUIRED_FILE_ROLES = (
    "healthbench_full",
    "psych_responses",
    "psych_grades",
    "hbp_zip",
    "pilot_ids",
)

_SCALAR_STR = ("scalar", "str")
_SCALAR_INT = ("scalar", "int")
_SCALAR_FLOAT = ("scalar", "float")
_SCALAR_BOOL = ("scalar", "bool")
_SCALAR_NULL = ("scalar", "null")
_JSON_WS = " \t\r\n"
_MAX_JSON_DEPTH = 64


def _is_strict_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_within_root(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _matches_expected_type(val: object, expected_type: str) -> bool:
    if expected_type == "str":
        return isinstance(val, str)
    if expected_type == "int":
        return _is_strict_int(val)
    if expected_type == "bool":
        return isinstance(val, bool)
    if expected_type == "number":
        return (
            isinstance(val, (int, float))
            and not isinstance(val, bool)
            and math.isfinite(val)
        )
    if expected_type == "list[str]":
        return isinstance(val, list) and all(isinstance(x, str) for x in val)
    if expected_type == "list[bool]":
        return isinstance(val, list) and all(isinstance(x, bool) for x in val)
    if expected_type == "list[dict]":
        return isinstance(val, list) and all(isinstance(x, dict) for x in val)
    return False


def _actual_type_label(val: object) -> str:
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, list):
        elem_types = sorted({"bool" if isinstance(x, bool) else type(x).__name__ for x in val})
        return f"list[{','.join(elem_types)}]"
    return type(val).__name__


def _skip_ws(s: str, idx: int) -> int:
    n = len(s)
    while idx < n and s[idx] in _JSON_WS:
        idx += 1
    return idx


def _skip_json_string(s: str, idx: int) -> int:
    """校验 RFC-8259 字符串语法并跳过内容，不解码保留业务字符串值。"""
    n = len(s)
    i = idx + 1
    while i < n:
        ch = s[i]
        if ch == '"':
            return i + 1
        if ch == "\\":
            i += 1
            if i >= n:
                raise ValueError("未闭合字符串转义")
            esc = s[i]
            if esc in '"\\/bfnrt':
                i += 1
            elif esc == "u":
                if i + 4 >= n:
                    raise ValueError("不完整的 \\u 转义")
                for k in range(i + 1, i + 5):
                    if s[k] not in "0123456789abcdefABCDEF":
                        raise ValueError("非法 \\u 十六进制转义")
                i += 5
            else:
                raise ValueError(f"非法转义字符: \\{esc}")
        else:
            if ord(ch) < 0x20:
                raise ValueError("字符串含未转义控制字符")
            i += 1
    raise ValueError("未闭合 JSON 字符串")


def _scan_json_number(s: str, idx: int) -> tuple[tuple, int]:
    """按 RFC-8259 扫描 JSON 数字，只返回 int/float 结构标签，不解码数值。"""
    n = len(s)
    i = idx
    if s[i] == "-":
        i += 1
        if i >= n:
            raise ValueError("孤立负号")
    if s[i] == "0":
        i += 1
        if i < n and "0" <= s[i] <= "9":
            raise ValueError("JSON 数字不允许前导零")
    elif "1" <= s[i] <= "9":
        i += 1
        while i < n and "0" <= s[i] <= "9":
            i += 1
    else:
        raise ValueError("非法 JSON 数字起始")

    is_float = False
    if i < n and s[i] == ".":
        is_float = True
        i += 1
        if i >= n or not ("0" <= s[i] <= "9"):
            raise ValueError("小数点后缺数字")
        while i < n and "0" <= s[i] <= "9":
            i += 1

    if i < n and s[i] in ("e", "E"):
        is_float = True
        i += 1
        if i < n and s[i] in ("+", "-"):
            i += 1
        if i >= n or not ("0" <= s[i] <= "9"):
            raise ValueError("指数部分缺数字")
        while i < n and "0" <= s[i] <= "9":
            i += 1

    return (_SCALAR_FLOAT if is_float else _SCALAR_INT), i


def _scan_json_value(s: str, idx: int, depth: int) -> tuple[tuple, int]:
    if depth > _MAX_JSON_DEPTH:
        raise ValueError("JSON 嵌套层级超限")
    n = len(s)
    idx = _skip_ws(s, idx)
    if idx >= n:
        raise ValueError("意外的输入结尾")
    ch = s[idx]
    if ch == '"':
        return _SCALAR_STR, _skip_json_string(s, idx)
    if ch == "-" or ("0" <= ch <= "9"):
        return _scan_json_number(s, idx)
    if s.startswith("true", idx):
        return _SCALAR_BOOL, idx + 4
    if s.startswith("false", idx):
        return _SCALAR_BOOL, idx + 5
    if s.startswith("null", idx):
        return _SCALAR_NULL, idx + 4
    if ch == "[":
        i = _skip_ws(s, idx + 1)
        if i < n and s[i] == "]":
            return ("list", (), ()), i + 1
        elem_kinds: set[str] = set()
        dict_items: list[tuple[int, dict[str, tuple]]] = []
        item_idx = 0
        while True:
            elem_node, i = _scan_json_value(s, i, depth + 1)
            if elem_node[0] == "scalar":
                elem_kinds.add(elem_node[1])
            else:
                elem_kinds.add(elem_node[0])
            if elem_node[0] == "dict":
                dict_items.append((item_idx, elem_node[1]))
            item_idx += 1
            i = _skip_ws(s, i)
            if i >= n:
                raise ValueError("未闭合 JSON 数组")
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if i >= n or s[i] == "]":
                    raise ValueError("JSON 数组尾随逗号非法")
                continue
            if s[i] == "]":
                return ("list", tuple(sorted(elem_kinds)), tuple(dict_items)), i + 1
            raise ValueError("JSON 数组分隔符错误")
    if ch == "{":
        i = _skip_ws(s, idx + 1)
        if i < n and s[i] == "}":
            return ("dict", {}), i + 1
        fields: dict[str, tuple] = {}
        while True:
            if i >= n or s[i] != '"':
                raise ValueError("JSON 对象键必须为字符串")
            key, i = _json_scanstring(s, i + 1, True)
            i = _skip_ws(s, i)
            if i >= n or s[i] != ":":
                raise ValueError("JSON 对象缺冒号")
            val_node, i = _scan_json_value(s, i + 1, depth + 1)
            fields[key] = val_node
            i = _skip_ws(s, i)
            if i >= n:
                raise ValueError("未闭合 JSON 对象")
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if i >= n or s[i] != '"':
                    raise ValueError("JSON 对象尾随逗号或非字符串键")
                continue
            if s[i] == "}":
                return ("dict", fields), i + 1
            raise ValueError("JSON 对象分隔符错误")
    raise ValueError(f"非法 JSON 字符: {ch!r}")


def _parse_json_structure(raw_line: str) -> tuple:
    """只解析单行 JSON 的键名和值类型标签，不将布尔向量或分数解码为 Python 值。"""
    node, end_idx = _scan_json_value(raw_line, 0, 0)
    end_idx = _skip_ws(raw_line, end_idx)
    if end_idx != len(raw_line):
        raise ValueError("JSON 行末尾存在多余字符")
    return node


def _matches_expected_struct_type(node: tuple, expected_type: str) -> bool:
    ntag = node[0]
    if expected_type == "str":
        return node == _SCALAR_STR
    if expected_type == "int":
        return node == _SCALAR_INT
    if expected_type == "bool":
        return node == _SCALAR_BOOL
    if expected_type == "number":
        return node in (_SCALAR_INT, _SCALAR_FLOAT)
    if expected_type == "list[str]":
        return ntag == "list" and all(k == "str" for k in node[1])
    if expected_type == "list[bool]":
        return ntag == "list" and all(k == "bool" for k in node[1])
    if expected_type == "list[dict]":
        return ntag == "list" and all(k == "dict" for k in node[1])
    return False


def _actual_struct_type_label(node: tuple) -> str:
    if node[0] == "scalar":
        return node[1]
    if node[0] == "dict":
        return "dict"
    if node[0] == "list":
        return f"list[{','.join(node[1])}]"
    return str(node[0])


def verify_input_manifest(root: Path, manifest_path: Path) -> tuple[pl.FailureReport, dict]:
    """§3.1①：核对输入清单中每个实际输入文件（含 ZIP 成员及冻结四段交集）的字节数与 SHA-256。"""
    rep = pl.FailureReport(ok=True)
    if not manifest_path.exists():
        return pl.FailureReport(ok=False, reasons=[f"缺输入清单: {manifest_path.name}"]), {}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    except Exception as e:
        return pl.FailureReport(ok=False, reasons=[f"输入清单 JSON 解析失败: {e}"]), {}

    if not isinstance(manifest, dict):
        return pl.FailureReport(ok=False, reasons=["输入清单顶层必须为 JSON 对象"]), {}

    files_cfg = manifest.get("files")
    if not isinstance(files_cfg, dict):
        return pl.FailureReport(ok=False, reasons=["输入清单缺 files 对象"]), {}

    for role in REQUIRED_FILE_ROLES:
        if role not in files_cfg:
            rep.reasons.append(f"输入清单缺必需条目: {role}")
            rep.ok = False

    if not rep.ok:
        return rep, manifest

    for role, entry in files_cfg.items():
        if (
            not isinstance(entry, dict)
            or "path" not in entry
            or not isinstance(entry["path"], str)
            or not entry["path"]
            or "bytes" not in entry
            or not _is_strict_int(entry["bytes"])
            or "sha256" not in entry
            or not isinstance(entry["sha256"], str)
        ):
            rep.reasons.append(f"清单条目格式不完整: {role}")
            rep.ok = False
            continue
        rel_path = entry["path"]
        target = root / rel_path
        if not _is_within_root(root, target):
            rep.reasons.append(f"输入文件路径越界（禁止访问工作目录外）: {rel_path}")
            rep.ok = False
            continue
        if not target.exists() or not target.is_file():
            rep.reasons.append(f"输入文件不存在: {rel_path}")
            rep.ok = False
            continue
        actual_bytes = target.stat().st_size
        if actual_bytes != entry["bytes"]:
            rep.reasons.append(
                f"输入文件字节数不符 ({role}: {rel_path}): 实际 {actual_bytes} != 清单 {entry['bytes']}"
            )
            rep.ok = False
            continue
        actual_sha = gate.sha256_file(target)
        if actual_sha != entry["sha256"]:
            rep.reasons.append(
                f"输入文件 SHA-256 摘要不符 ({role}: {rel_path}): 实际 {actual_sha} != 清单 {entry['sha256']}"
            )
            rep.ok = False
            continue

        if role == "hbp_zip":
            member_name = entry.get("member")
            member_bytes = entry.get("member_bytes")
            member_sha256 = entry.get("member_sha256")
            if (
                not isinstance(member_name, str)
                or not member_name
                or not _is_strict_int(member_bytes)
                or not isinstance(member_sha256, str)
                or not member_sha256
            ):
                rep.reasons.append(
                    "hbp_zip 清单缺必需成员登记项（member / member_bytes / member_sha256）"
                )
                rep.ok = False
                continue
            try:
                with zipfile.ZipFile(target, "r") as zf:
                    if member_name not in zf.namelist():
                        rep.reasons.append(f"hbp_zip 压缩包内缺成员: {member_name}")
                        rep.ok = False
                        continue
                    data_bytes = zf.read(member_name)
            except Exception as e:
                rep.reasons.append(f"hbp_zip 读取失败: {e}")
                rep.ok = False
                continue
            if len(data_bytes) != member_bytes:
                rep.reasons.append(
                    f"hbp_zip 成员字节数不符 ({member_name}): 实际 {len(data_bytes)} != 清单 {member_bytes}"
                )
                rep.ok = False
            m_sha = hashlib.sha256(data_bytes).hexdigest()
            if m_sha != member_sha256:
                rep.reasons.append(
                    f"hbp_zip 成员 SHA-256 摘要不符 ({member_name}): 实际 {m_sha} != 清单 {member_sha256}"
                )
                rep.ok = False

    # 额外检查 pilot_ids 路径必须指向固定冻结路径 evidence/pilot_ids.txt（缺 path 时上面已登记，不抛 KeyError）
    pilot_entry = files_cfg.get("pilot_ids")
    if isinstance(pilot_entry, dict) and isinstance(pilot_entry.get("path"), str) and pilot_entry["path"]:
        pilot_rel = Path(pilot_entry["path"]).as_posix()
        if pilot_rel != spec.PILOT_EXCLUDE_FILE:
            rep.reasons.append(
                f"pilot_ids 路径必须固定为 {spec.PILOT_EXCLUDE_FILE}，实际为 {pilot_rel}"
            )
            rep.ok = False

    # 核对清单必须登记冻结的四段交集 pilot_psych_intersection
    rosters = manifest.get("rosters")
    if not isinstance(rosters, dict):
        rep.reasons.append("输入清单缺冻结名册 rosters 对象")
        rep.ok = False
    else:
        exp_inter = rosters.get("pilot_psych_intersection")
        if (
            not isinstance(exp_inter, list)
            or not all(isinstance(x, str) and bool(x) for x in exp_inter)
            or len(exp_inter) != len(set(exp_inter))
            or len(exp_inter) != spec.PILOT_EXCLUDE_EXPECTED
        ):
            rep.reasons.append(
                f"输入清单缺或格式错误的 pilot_psych_intersection（须为 {spec.PILOT_EXCLUDE_EXPECTED} 段不同 ID）"
            )
            rep.ok = False

    return rep, manifest


def _split_schema_fields(source_schema: dict) -> tuple[dict, dict[str, dict[str, dict]]]:
    fields_spec: dict = source_schema.get("fields", {})
    top_fields = {k: v for k, v in fields_spec.items() if "parent" not in v}
    child_fields_by_parent: dict[str, dict[str, dict]] = {}
    for fname, fspec in fields_spec.items():
        parent = fspec.get("parent")
        if parent:
            child_fields_by_parent.setdefault(parent, {})[fname] = fspec
    return top_fields, child_fields_by_parent


def _check_stream_schema(lines_iter: Iterable[str],
                         source_name: str,
                         source_schema: dict,
                         sample_lines: int) -> list[str]:
    """只扫描前 sample_lines 行的键名与值类型标签，不解码业务值，遇错即停。"""
    reasons: list[str] = []
    top_fields, child_fields_by_parent = _split_schema_fields(source_schema)

    checked = 0
    for line_no, raw_line in enumerate(lines_iter, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        checked += 1
        try:
            node = _parse_json_structure(stripped)
        except Exception as e:
            reasons.append(f"结构核对 JSON 解析失败 ({source_name} 第 {line_no} 行): {e}")
            break
        if node[0] != "dict":
            reasons.append(f"结构核对行非 JSON 对象 ({source_name} 第 {line_no} 行)")
            break

        row_fields: dict[str, tuple] = node[1]
        for logical_name, fspec in top_fields.items():
            key_name = fspec["key"]
            exp_type = fspec["type"]
            if key_name not in row_fields:
                reasons.append(
                    f"结构核对缺键 ({source_name} 第 {line_no} 行): 逻辑字段 {logical_name} 缺键 '{key_name}'"
                )
                continue
            val_node = row_fields[key_name]
            if not _matches_expected_struct_type(val_node, exp_type):
                reasons.append(
                    f"结构核对类型不符 ({source_name} 第 {line_no} 行 键 '{key_name}'): "
                    f"预期 {exp_type}，实际 {_actual_struct_type_label(val_node)}"
                )
                continue
            if logical_name in child_fields_by_parent and val_node[0] == "list":
                for item_idx, elem_fields in val_node[2]:
                    for c_name, c_spec in child_fields_by_parent[logical_name].items():
                        c_key = c_spec["key"]
                        c_type = c_spec["type"]
                        if c_key not in elem_fields:
                            reasons.append(
                                f"结构核对子对象缺键 ({source_name} 第 {line_no} 行 {key_name}[{item_idx}]): "
                                f"逻辑字段 {c_name} 缺键 '{c_key}'"
                            )
                            continue
                        if not _matches_expected_struct_type(elem_fields[c_key], c_type):
                            reasons.append(
                                f"结构核对子对象类型不符 ({source_name} 第 {line_no} 行 {key_name}[{item_idx}].{c_key}): "
                                f"预期 {c_type}，实际 {_actual_struct_type_label(elem_fields[c_key])}"
                            )

        if reasons or checked >= sample_lines:
            break

    if not reasons and checked == 0:
        reasons.append(f"结构核对失败 ({source_name}): 文件为空")
    return reasons


def verify_input_schemas(root: Path, manifest: dict, schema: dict) -> pl.FailureReport:
    """正式分支结构核对：只读每个来源前若干行的键名和值类型，首个来源失败即停止。"""
    sample_raw = schema.get("schema_check_sample_lines", 5)
    sample_lines = sample_raw if _is_strict_int(sample_raw) and sample_raw > 0 else 5
    sources = schema.get("sources", {})
    files_cfg = manifest["files"]

    jsonl_roles = (
        ("healthbench_full", "healthbench_full"),
        ("psych_responses", "psych_responses"),
        ("psych_grades", "psych_grades"),
    )
    for role, schema_name in jsonl_roles:
        fpath = root / files_cfg[role]["path"]
        with open(fpath, "r", encoding="utf8") as fh:
            errs = _check_stream_schema(fh, schema_name, sources[schema_name], sample_lines)
        if errs:
            return pl.FailureReport(ok=False, reasons=errs)

    # Professional 压缩包成员声明一致性核对（不得择一）及结构核对
    prof_schema = sources["hbp_professional"]
    zip_entry = files_cfg["hbp_zip"]
    manifest_member = zip_entry.get("member")
    schema_member = prof_schema.get("archive_member")
    if (
        not isinstance(manifest_member, str)
        or not manifest_member
        or not isinstance(schema_member, str)
        or not schema_member
    ):
        return pl.FailureReport(
            ok=False,
            reasons=["结构核对失败 (hbp_professional): 清单或 input_schema 缺压缩包成员名声明"],
        )
    if manifest_member != schema_member:
        return pl.FailureReport(
            ok=False,
            reasons=[
                f"结构核对失败 (hbp_professional): 清单成员 '{manifest_member}' "
                f"与 input_schema.json 映射成员 '{schema_member}' 不一致"
            ],
        )

    zip_path = root / zip_entry["path"]
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            if schema_member not in zf.namelist():
                return pl.FailureReport(
                    ok=False,
                    reasons=[f"结构核对失败 (hbp_professional): 压缩包缺成员 {schema_member}"],
                )
            with zf.open(schema_member, "r") as raw_member:
                text_stream = io.TextIOWrapper(raw_member, encoding="utf8")
                errs = _check_stream_schema(
                    text_stream, "hbp_professional", prof_schema, sample_lines
                )
                if errs:
                    return pl.FailureReport(ok=False, reasons=errs)
    except Exception as e:
        return pl.FailureReport(
            ok=False,
            reasons=[f"结构核对读取 hbp_professional 失败: {e}"],
        )

    return pl.FailureReport(ok=True)


def _validate_decoded_row(obj: object,
                          source_name: str,
                          line_no: int,
                          top_fields: dict,
                          child_fields_by_parent: dict[str, dict[str, dict]]) -> list[str]:
    if not isinstance(obj, dict):
        return [f"结构核对行非 JSON 对象 ({source_name} 第 {line_no} 行)"]
    reasons: list[str] = []
    for logical_name, fspec in top_fields.items():
        key_name = fspec["key"]
        exp_type = fspec["type"]
        if key_name not in obj:
            reasons.append(
                f"结构核对缺键 ({source_name} 第 {line_no} 行): 逻辑字段 {logical_name} 缺键 '{key_name}'"
            )
            continue
        val = obj[key_name]
        if not _matches_expected_type(val, exp_type):
            reasons.append(
                f"结构核对类型不符 ({source_name} 第 {line_no} 行 键 '{key_name}'): "
                f"预期 {exp_type}，实际 {_actual_type_label(val)}"
            )
            continue
        if logical_name in child_fields_by_parent and isinstance(val, list):
            for item_idx, elem in enumerate(val):
                if not isinstance(elem, dict):
                    reasons.append(
                        f"结构核对子对象非字典 ({source_name} 第 {line_no} 行 {key_name}[{item_idx}])"
                    )
                    continue
                for c_name, c_spec in child_fields_by_parent[logical_name].items():
                    c_key = c_spec["key"]
                    c_type = c_spec["type"]
                    if c_key not in elem:
                        reasons.append(
                            f"结构核对子对象缺键 ({source_name} 第 {line_no} 行 {key_name}[{item_idx}]): "
                            f"逻辑字段 {c_name} 缺键 '{c_key}'"
                        )
                        continue
                    if not _matches_expected_type(elem[c_key], c_type):
                        reasons.append(
                            f"结构核对子对象类型不符 ({source_name} 第 {line_no} 行 {key_name}[{item_idx}].{c_key}): "
                            f"预期 {c_type}，实际 {_actual_type_label(elem[c_key])}"
                        )
    return reasons


def _load_validated_jsonl_stream(lines_iter: Iterable[str],
                                 source_name: str,
                                 source_schema: dict) -> tuple[list[dict], list[str]]:
    """逐行解码并按 input_schema.json 严格校验全文件（第 6 行起缺键或非整数点值同样拦截）。"""
    top_fields, child_fields_by_parent = _split_schema_fields(source_schema)
    records: list[dict] = []
    for line_no, line in enumerate(lines_iter, start=1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception as e:
            return [], [f"JSON 解析失败 ({source_name} 第 {line_no} 行): {e}"]
        errs = _validate_decoded_row(
            obj, source_name, line_no, top_fields, child_fields_by_parent
        )
        if errs:
            return [], errs
        records.append(obj)
    if not records:
        return [], [f"结构核对失败 ({source_name}): 文件为空"]
    return records, []


def _load_validated_jsonl_file(path: Path,
                               source_name: str,
                               source_schema: dict) -> tuple[list[dict], list[str]]:
    with open(path, "r", encoding="utf8") as fh:
        return _load_validated_jsonl_stream(fh, source_name, source_schema)


def run_real_branch(root: Path) -> tuple[int, dict]:
    """门禁核对 -> 清单核对 -> 结构核对 -> 映射装配 -> 验收 -> 正式分析。"""
    chk = gate.check_gate(root)
    if not chk["allowed"]:
        return 2, dict(
            allowed=False,
            status="gate_rejected",
            reasons=chk["reasons"],
            synthetic=False,
        )

    manifest_path = root / spec.INPUT_MANIFEST_FILE
    m_rep, manifest = verify_input_manifest(root, manifest_path)
    if not m_rep.ok:
        return 1, dict(
            synthetic=False,
            status="manifest_failed",
            reasons=m_rep.reasons,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    schema_path = root / spec.INPUT_SCHEMA_FILE
    if not schema_path.exists():
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=[f"缺结构映射文件: {spec.INPUT_SCHEMA_FILE}"],
            decision=pl.classify(None, 0, 0, None, False, False),
        )
    schema = json.loads(schema_path.read_text(encoding="utf8"))

    s_rep = verify_input_schemas(root, manifest, schema)
    if not s_rep.ok:
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=s_rep.reasons,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    # 通过 input_schema.json 的字段映射装配数据
    files_cfg = manifest["files"]
    rosters = manifest.get("rosters", {})
    sources = schema["sources"]

    # 1. 冻结试点名单（50 段）、对话名册（611 段）、模型名册（28 个）、裁判名册（3 位）与交集（4 段）核对
    pilot_path = root / spec.PILOT_EXCLUDE_FILE
    pilot_raw = [
        x.strip() for x in pilot_path.read_text(encoding="utf8").splitlines() if x.strip()
    ]
    roster_errors: list[str] = []
    if len(pilot_raw) != len(set(pilot_raw)):
        roster_errors.append("上界试点名单含重复 ID")
    if len(pilot_raw) != spec.PILOT_TOTAL_EXPECTED:
        roster_errors.append(
            f"上界试点名单行数不等于 {spec.PILOT_TOTAL_EXPECTED}: 实际 {len(pilot_raw)}"
        )
    pilot_50 = frozenset(pilot_raw)

    exp_dialogs_list = rosters.get("expected_dialogs")
    exp_models_list = rosters.get("expected_models")
    exp_judges_list = rosters.get("expected_judges")
    exp_inter_list = rosters.get("pilot_psych_intersection")
    if not (
        isinstance(exp_dialogs_list, list)
        and isinstance(exp_models_list, list)
        and isinstance(exp_judges_list, list)
        and isinstance(exp_inter_list, list)
    ):
        return 1, dict(
            synthetic=False,
            status="validation_failed",
            validation=dict(ok=False, reasons=["输入清单缺冻结名册 rosters 或四段交集"]),
            decision=pl.classify(None, 0, 0, None, False, False),
        )
    if (
        not all(isinstance(x, str) and bool(x) for x in exp_dialogs_list)
        or len(exp_dialogs_list) != len(set(exp_dialogs_list))
        or len(exp_dialogs_list) != spec.N_DIALOGS_PSYCH
    ):
        roster_errors.append(
            f"冻结对话名册不等于 {spec.N_DIALOGS_PSYCH} 段不同对话: 实际 {len(exp_dialogs_list)}"
        )
    if (
        not all(isinstance(x, str) and bool(x) for x in exp_models_list)
        or len(exp_models_list) != len(set(exp_models_list))
        or len(exp_models_list) != spec.N_MODELS
    ):
        roster_errors.append(f"冻结模型名册不等于 {spec.N_MODELS} 个不同模型")
    if (
        not all(isinstance(x, str) and bool(x) for x in exp_judges_list)
        or len(exp_judges_list) != len(set(exp_judges_list))
        or len(exp_judges_list) != spec.N_JUDGES
    ):
        roster_errors.append(f"冻结裁判名册不等于 {spec.N_JUDGES} 位不同裁判")

    expected_dialogs = frozenset(x for x in exp_dialogs_list if isinstance(x, str))
    expected_models = frozenset(x for x in exp_models_list if isinstance(x, str))
    expected_judges = tuple(x for x in exp_judges_list if isinstance(x, str))

    pilot_inter = pilot_50 & expected_dialogs
    if len(pilot_inter) != spec.PILOT_EXCLUDE_EXPECTED:
        roster_errors.append(
            f"试点名单与 Psych 对话名册交集不等于 {spec.PILOT_EXCLUDE_EXPECTED} 段: 实际 {len(pilot_inter)}"
        )
    if (
        not all(isinstance(x, str) and bool(x) for x in exp_inter_list)
        or len(exp_inter_list) != len(set(exp_inter_list))
        or set(exp_inter_list) != set(pilot_inter)
    ):
        roster_errors.append("试点与 Psych 交集与清单冻结的 pilot_psych_intersection 不一致")

    if roster_errors:
        return 1, dict(
            synthetic=False,
            status="validation_failed",
            validation=dict(ok=False, reasons=roster_errors),
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    # 2. 逐行严格校验并读取四个输入源（防第 6 行起缺键或非整数点值）
    hb_records, hb_errs = _load_validated_jsonl_file(
        root / files_cfg["healthbench_full"]["path"],
        "healthbench_full",
        sources["healthbench_full"],
    )
    if hb_errs:
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=hb_errs,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    resp_records, resp_errs = _load_validated_jsonl_file(
        root / files_cfg["psych_responses"]["path"],
        "psych_responses",
        sources["psych_responses"],
    )
    if resp_errs:
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=resp_errs,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    grade_records, grade_errs = _load_validated_jsonl_file(
        root / files_cfg["psych_grades"]["path"],
        "psych_grades",
        sources["psych_grades"],
    )
    if grade_errs:
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=grade_errs,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    prof_spec = sources["hbp_professional"]
    zip_entry = files_cfg["hbp_zip"]
    member_name = prof_spec["archive_member"]
    with zipfile.ZipFile(root / zip_entry["path"], "r") as zf:
        with zf.open(member_name, "r") as raw_m:
            prof_records, prof_errs = _load_validated_jsonl_stream(
                io.TextIOWrapper(raw_m, encoding="utf8"),
                "hbp_professional",
                prof_spec,
            )
    if prof_errs:
        return 1, dict(
            synthetic=False,
            status="schema_failed",
            reasons=prof_errs,
            decision=pl.classify(None, 0, 0, None, False, False),
        )

    # 3. 构造 schema 映射参数并装配
    hb_spec = sources["healthbench_full"]
    hb_f = hb_spec["fields"]
    hb_pref = hb_spec.get("tag_prefixes", {})
    dialog_fm = dict(
        id_key=hb_f["dialog_id"]["key"],
        rubrics_key=hb_f["rubrics"]["key"],
        points_key=hb_f["rubric_points"]["key"],
        tags_key=hb_f["rubric_tags"]["key"],
        example_tags_key=hb_f["example_tags"]["key"],
        use_case_key=None,
        theme_prefix=hb_pref.get("theme", "theme:"),
        axis_prefix=hb_pref.get("axis", "axis:"),
    )

    pr_f = sources["psych_responses"]["fields"]
    resp_fm = dict(
        dialog_id=pr_f["dialog_id"]["key"],
        model=pr_f["model"]["key"],
    )

    pg_f = sources["psych_grades"]["fields"]
    grade_fm = dict(
        dialog_id=pg_f["dialog_id"]["key"],
        model=pg_f["model"]["key"],
        judge=pg_f["judge"]["key"],
        criteria_met=pg_f["criteria_met"]["key"],
        published_score=pg_f["published_score"]["key"],
    )
    if "grade_item_met" in pg_f:
        grade_fm["item_bool_key"] = pg_f["grade_item_met"]["key"]

    assembled = pl.assemble_from_records(
        hb_records,
        resp_records,
        grade_records,
        expected_dialogs=expected_dialogs,
        expected_models=expected_models,
        expected_judges=expected_judges,
        dialog_field_map=dialog_fm,
        response_field_map=resp_fm,
        grade_field_map=grade_fm,
    )

    # 主库全库正分和检查（PREREG §5）
    post_errors: list[str] = []
    for did, conv in assembled["full_dialogs"].items():
        if sum(p for p in conv.rubric_points if p > 0) <= 0:
            post_errors.append(f"主库对话正分总和不大于零: {did}")

    # 4. 装配 Professional 压缩包成员（检测重复主键与正分和）
    prof_f = prof_spec["fields"]
    prof_fm = dict(
        id_key=prof_f["dialog_id"]["key"],
        rubrics_key=prof_f["rubrics"]["key"],
        points_key=prof_f["rubric_points"]["key"],
        tags_key=None,
        example_tags_key=None,
        use_case_key=prof_f["use_case"]["key"],
    )
    prof_dialogs: dict[str, pl.Conversation] = {}
    for rec in prof_records:
        try:
            pconv = pl.conversation_from_record(rec, **prof_fm)
        except pl.RecordFormatError as e:
            post_errors.append(f"Professional 记录格式错误: {e}")
            continue
        if pconv.dialog_id in prof_dialogs:
            post_errors.append(f"Professional 重复主键: {pconv.dialog_id}")
            continue
        if sum(p for p in pconv.rubric_points if p > 0) <= 0:
            post_errors.append(f"Professional 正分总和不大于零: {pconv.dialog_id}")
        prof_dialogs[pconv.dialog_id] = pconv

    inp_data: pl.InputData = assembled["input_data"]
    if post_errors:
        inp_data = pl.InputData(
            dialogs=inp_data.dialogs,
            judges=inp_data.judges,
            models=inp_data.models,
            responses=inp_data.responses,
            assembly_errors=inp_data.assembly_errors + tuple(post_errors),
        )

    out = pl.run_pipeline(
        inp_data,
        pilot_50,
        expected_dialogs=expected_dialogs,
        expected_models=expected_models,
        published_scores=assembled["published_scores"],
        synthetic=False,
        expected_judges=expected_judges,
        q2_main_dialogs=assembled["full_dialogs"],
        q2_professional_dialogs=prof_dialogs,
    )

    # PREREG §8 第 155 行敏感性分析：加回 4 段试点重建描述（不产生第二个主结论）
    if out.get("status") == "ok":
        sens = pl.run_pipeline(
            inp_data,
            frozenset(),
            expected_dialogs=expected_dialogs,
            expected_models=expected_models,
            published_scores=assembled["published_scores"],
            synthetic=False,
            expected_judges=expected_judges,
            q2_main_dialogs=assembled["full_dialogs"],
            q2_professional_dialogs=prof_dialogs,
        )
        out["sensitivity_include_pilot"] = dict(
            population=sens.get("population"),
            main=sens.get("main"),
            q3=sens.get("q3"),
            note="敏感性分析：加回 4 段试点从头重建，仅作描述，不参与主结论判定",
        )

    rc = 0 if out.get("status") in ("ok", "empty_population") else 1
    return rc, out
