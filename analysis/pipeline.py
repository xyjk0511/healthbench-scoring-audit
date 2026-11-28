"""p10c 正式分析程序核心（PREREG 第 3.1 版草稿 §3-§6）。

按 PREREG 顺序：§3.1 输入验收 -> §3.2 阴性对照（在任何筛选之前）->
§3.3 分析总体 -> §3.4 三取二合并/中位参照线/H -> §3.5 theta/theta_0/
机械下界 -> §3.6 整群重抽 -> §3.7 同时报告项 -> §4 判定规则 ->
§5 Q2 -> §6 Q3。

本模块对真实数据和合成数据走同一条管线；真实数据入口的默认拒绝门禁
在 gate.py，清单/结构核对与文件装配在 real_io.py。
全部条件比例的零分母一律记 NA，不填 0（§3.7）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Iterable, Optional

import numpy as np

import spec


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Conversation:
    """一段对话（对应主库或 Professional 一段）：冻结 ID 与逐条细则点值。"""
    dialog_id: str
    rubric_points: tuple[int, ...]
    theme: Optional[str] = None                 # §5 Q2 分层用：主题
    most_negative_axis: Optional[tuple[str, ...]] = None  # §5：最负细则所属轴集合
    use_case: Optional[str] = None              # §5：Professional 的 use_case


@dataclass(frozen=True)
class Response:
    """一个回答单位：一个模型对一段对话的一个回答（§0）。"""
    dialog_id: str
    model: str
    # 三位裁判各自对本回答的逐条判定（布尔元组，长度 = len(rubric_points)）。
    judgments: tuple[tuple[bool, ...], ...]
    # 对应每条判定的裁判身份（用于 §3.1② 逐回答核对三位不同预定裁判）。
    judge_ids: Optional[tuple[str, ...]] = None


@dataclass
class InputData:
    """§3.1 验收的输入容器。responses 按 (dialog_id, model) 唯一。"""
    dialogs: dict[str, Conversation]            # 分析名册中的对话（Psych 611 段）
    judges: tuple[str, ...]                     # 三位预定裁判名册
    models: tuple[str, ...]                     # 候选模型名册（28 个）
    responses: dict[tuple[str, str], Response]  # (dialog_id, model) -> 回答
    assembly_errors: tuple[str, ...] = ()       # 建字典前捕获的重复主键/连接一对多等错误


@dataclass
class FailureReport:
    """§4 第 1 步：验收失败状态。只报告失败状态，不报告任何实测结果。"""
    ok: bool
    reasons: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 建字典前的无损记录装配（捕获重复主键、缺键、非整数点值与一对多）
# ---------------------------------------------------------------------------

class RecordFormatError(ValueError):
    """原始记录缺键或字段类型不合法（如非整数点值）。"""


def _is_strict_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _extract_prefixed_tags(tags: Iterable[str], prefix: str) -> tuple[str, ...]:
    found = []
    for t in tags:
        if isinstance(t, str) and t.startswith(prefix):
            val = t[len(prefix):]
            if val and val not in found:
                found.append(val)
    return tuple(found)


def conversation_from_record(rec: dict,
                             *,
                             id_key: str = "prompt_id",
                             rubrics_key: str = "rubrics",
                             points_key: str = "points",
                             tags_key: Optional[str] = "tags",
                             example_tags_key: Optional[str] = "example_tags",
                             use_case_key: Optional[str] = None,
                             theme_prefix: str = "theme:",
                             axis_prefix: str = "axis:",
                             ) -> Conversation:
    """按映射键名将单条原始对话记录转为不可变 Conversation（严格校验 int 点值，绝不截断）。"""
    if not isinstance(rec, dict):
        raise RecordFormatError("对话记录非字典对象")
    if id_key not in rec or not isinstance(rec[id_key], str):
        raise RecordFormatError(f"对话记录缺字符串主键 '{id_key}'")
    did = rec[id_key]
    if rubrics_key not in rec or not isinstance(rec[rubrics_key], list):
        raise RecordFormatError(f"对话 {did} 缺列表字段 '{rubrics_key}'")
    rubs = rec[rubrics_key]

    pts_list: list[int] = []
    for idx, r in enumerate(rubs):
        if not isinstance(r, dict) or points_key not in r:
            raise RecordFormatError(f"对话 {did} rubrics[{idx}] 缺字段 '{points_key}'")
        raw_pt = r[points_key]
        if not _is_strict_int(raw_pt):
            raise RecordFormatError(
                f"对话 {did} rubrics[{idx}].{points_key} 必须为整数 int，实际为 {raw_pt!r}"
            )
        pts_list.append(raw_pt)
    pts = tuple(pts_list)

    theme_val: Optional[str] = None
    if example_tags_key and example_tags_key in rec and rec[example_tags_key] is not None:
        if not isinstance(rec[example_tags_key], list):
            raise RecordFormatError(f"对话 {did} 字段 '{example_tags_key}' 必须为列表")
        themes = _extract_prefixed_tags(rec[example_tags_key], theme_prefix)
        if len(themes) == 1:
            theme_val = themes[0]
        elif len(themes) > 1:
            theme_val = "+".join(sorted(themes))

    axes_val: Optional[tuple[str, ...]] = None
    neg_pts = [p for p in pts if p < 0]
    if neg_pts and tags_key:
        n_min = min(neg_pts)
        axis_list: list[str] = []
        for r in rubs:
            if r[points_key] == n_min and tags_key in r and r[tags_key] is not None:
                if not isinstance(r[tags_key], list):
                    raise RecordFormatError(f"对话 {did} 细则字段 '{tags_key}' 必须为列表")
                for ax in _extract_prefixed_tags(r[tags_key], axis_prefix):
                    if ax not in axis_list:
                        axis_list.append(ax)
        axes_val = tuple(axis_list) if axis_list else None

    uc_val = rec.get(use_case_key) if use_case_key else None
    if uc_val is not None and not isinstance(uc_val, str):
        raise RecordFormatError(f"对话 {did} 字段 '{use_case_key}' 必须为字符串")
    return Conversation(
        dialog_id=did,
        rubric_points=pts,
        theme=theme_val,
        most_negative_axis=axes_val,
        use_case=uc_val,
    )


def assemble_from_records(
    dialog_records: Iterable[dict],
    response_records: Iterable[dict],
    grade_records: Iterable[dict],
    *,
    expected_dialogs: Optional[frozenset[str]] = None,
    expected_models: Optional[frozenset[str]] = None,
    expected_judges: tuple[str, ...] = (),
    dialog_field_map: Optional[dict] = None,
    response_field_map: Optional[dict] = None,
    grade_field_map: Optional[dict] = None,
) -> dict:
    """在建字典前检测缺键、非法点值与主库/回答/判定重复键，构造 InputData 与全库对话。"""
    d_fm = dialog_field_map or {}
    r_fm = response_field_map or {"dialog_id": "prompt_id", "model": "model"}
    g_fm = grade_field_map or {
        "dialog_id": "prompt_id",
        "model": "model",
        "judge": "judge",
        "criteria_met": "criteria_met",
        "published_score": "score",
    }

    errors: list[str] = []
    full_dialogs: dict[str, Conversation] = {}
    for row_idx, rec in enumerate(dialog_records, start=1):
        try:
            conv = conversation_from_record(rec, **d_fm)
        except RecordFormatError as e:
            errors.append(f"主库第 {row_idx} 行记录错误: {e}")
            continue
        if conv.dialog_id in full_dialogs:
            errors.append(f"主库重复 prompt_id（连接一对多）: {conv.dialog_id}")
            continue
        full_dialogs[conv.dialog_id] = conv

    seen_resp_keys: set[tuple[str, str]] = set()
    r_did_key = r_fm["dialog_id"]
    r_mod_key = r_fm["model"]
    for row_idx, rec in enumerate(response_records, start=1):
        if not isinstance(rec, dict) or r_did_key not in rec or r_mod_key not in rec:
            errors.append(f"回答表第 {row_idx} 行缺必需键")
            continue
        r_did, r_mod = rec[r_did_key], rec[r_mod_key]
        if not isinstance(r_did, str) or not isinstance(r_mod, str):
            errors.append(f"回答表第 {row_idx} 行主键非字符串")
            continue
        rk = (r_did, r_mod)
        if rk in seen_resp_keys:
            errors.append(f"回答表重复键: {rk}")
            continue
        seen_resp_keys.add(rk)

    seen_grade_keys: set[tuple[str, str, str]] = set()
    grouped_grades: dict[tuple[str, str], list[tuple[str, tuple, object]]] = {}
    published_scores: dict[tuple[str, str, str], object] = {}
    item_bool_key = g_fm.get("item_bool_key")
    req_g_keys = (
        g_fm["dialog_id"],
        g_fm["model"],
        g_fm["judge"],
        g_fm["criteria_met"],
        g_fm["published_score"],
    )
    for row_idx, rec in enumerate(grade_records, start=1):
        if not isinstance(rec, dict):
            errors.append(f"判定表第 {row_idx} 行非字典对象")
            continue
        missing_g = [k for k in req_g_keys if k not in rec]
        if missing_g:
            errors.append(f"判定表第 {row_idx} 行缺键: {missing_g}")
            continue
        did = rec[g_fm["dialog_id"]]
        m = rec[g_fm["model"]]
        jid = rec[g_fm["judge"]]
        if not (isinstance(did, str) and isinstance(m, str) and isinstance(jid, str)):
            errors.append(f"判定表第 {row_idx} 行标识字段非字符串")
            continue
        gk = (did, m, jid)
        if gk in seen_grade_keys:
            errors.append(f"判定表重复键: {gk}")
        else:
            seen_grade_keys.add(gk)
        raw_cm = rec[g_fm["criteria_met"]]
        if not isinstance(raw_cm, (list, tuple)):
            errors.append(f"判定表第 {row_idx} 行 criteria_met 非数组")
            continue
        if item_bool_key:
            if not all(isinstance(x, dict) and item_bool_key in x for x in raw_cm):
                errors.append(f"判定表第 {row_idx} 行 criteria_met 子项缺键 '{item_bool_key}'")
                continue
            cm_vec = tuple(x[item_bool_key] for x in raw_cm)
        else:
            cm_vec = tuple(raw_cm)
        sc = rec[g_fm["published_score"]]
        grouped_grades.setdefault((did, m), []).append((jid, cm_vec, sc))
        published_scores[gk] = sc

    if expected_dialogs is not None:
        psych_dialogs: dict[str, Conversation] = {}
        for did in sorted(expected_dialogs):
            if did not in full_dialogs:
                errors.append(f"对话名册 prompt_id 在主库缺失（连接失败）: {did}")
            else:
                psych_dialogs[did] = full_dialogs[did]
    else:
        psych_dialogs = dict(full_dialogs)

    judges_tuple = tuple(expected_judges)
    models_tuple = (
        tuple(sorted(expected_models))
        if expected_models is not None
        else tuple(sorted({m for _, m in seen_resp_keys}))
    )

    all_dm = seen_resp_keys | set(grouped_grades.keys())
    responses: dict[tuple[str, str], Response] = {}
    for dm in sorted(all_dm):
        did, m = dm
        if dm not in seen_resp_keys:
            errors.append(f"判定表存在回答表缺失的回答键: {dm}")
        g_list = grouped_grades.get(dm, [])
        j_ids_raw = [x[0] for x in g_list]
        if (
            len(judges_tuple) == spec.N_JUDGES
            and len(g_list) == spec.N_JUDGES
            and set(j_ids_raw) == set(judges_tuple)
            and len(set(j_ids_raw)) == spec.N_JUDGES
        ):
            by_j = {x[0]: x[1] for x in g_list}
            ordered_vecs = tuple(by_j[jid] for jid in judges_tuple)
            ordered_jids = judges_tuple
        else:
            ordered_vecs = tuple(x[1] for x in g_list)
            ordered_jids = tuple(j_ids_raw)
        responses[dm] = Response(
            dialog_id=did,
            model=m,
            judgments=ordered_vecs,
            judge_ids=ordered_jids,
        )

    input_data = InputData(
        dialogs=psych_dialogs,
        judges=judges_tuple,
        models=models_tuple,
        responses=responses,
        assembly_errors=tuple(errors),
    )
    return {
        "input_data": input_data,
        "full_dialogs": full_dialogs,
        "published_scores": published_scores,
    }


# ---------------------------------------------------------------------------
# §3.1 输入验收
# ---------------------------------------------------------------------------

def _score_matches_published(rubric_points: tuple[int, ...],
                             hits: tuple[bool, ...],
                             want: object) -> bool:
    """按 ref/healthbench_eval.py 逐行浮点复算或有理数容差 1e-12 核对发布 score。"""
    if isinstance(want, bool):
        return False
    s_exact = official_raw_score(rubric_points, hits)
    if isinstance(want, Fraction):
        return want == s_exact
    if isinstance(want, (int, float)):
        if not math.isfinite(want):
            return False
        s_float = official_raw_score_float(rubric_points, hits)
        if float(want) == s_float:
            return True
        return abs(Fraction(want) - s_exact) <= spec.SCORE_REPRO_TOL
    return False


def validate_inputs(data: InputData,
                    expected_dialogs: Optional[frozenset[str]] = None,
                    expected_models: Optional[frozenset[str]] = None,
                    published_scores: Optional[dict] = None,
                    expected_judges: Optional[Iterable[str]] = None,
                    *,
                    enforce_frozen_counts: bool = False,
                    ) -> FailureReport:
    """§3.1：以冻结名册为准逐项验收；任一项不满足即登记原因并失败，不抛异常。"""
    rep = FailureReport(ok=True)

    if data.assembly_errors:
        rep.reasons.extend(data.assembly_errors)
        rep.ok = False

    if enforce_frozen_counts:
        if len(data.dialogs) != spec.N_DIALOGS_PSYCH:
            rep.reasons.append(
                f"固定版本对话段数不等于 {spec.N_DIALOGS_PSYCH}: 实际 {len(data.dialogs)}"
            )
            rep.ok = False
        if expected_dialogs is not None and len(expected_dialogs) != spec.N_DIALOGS_PSYCH:
            rep.reasons.append(
                f"冻结对话名册段数不等于 {spec.N_DIALOGS_PSYCH}: 实际 {len(expected_dialogs)}"
            )
            rep.ok = False
        if len(data.models) != spec.N_MODELS or len(set(data.models)) != spec.N_MODELS:
            rep.reasons.append(
                f"固定版本候选模型数不等于 {spec.N_MODELS}: 实际 {len(data.models)}"
            )
            rep.ok = False
        if expected_models is not None and len(expected_models) != spec.N_MODELS:
            rep.reasons.append(
                f"冻结候选模型名册数不等于 {spec.N_MODELS}: 实际 {len(expected_models)}"
            )
            rep.ok = False

    if expected_dialogs is not None and set(data.dialogs) != set(expected_dialogs):
        rep.reasons.append("对话名册不一致：缺失或额外 prompt_id")
        rep.ok = False
    if expected_models is not None and set(data.models) != set(expected_models):
        rep.reasons.append("候选模型名册不一致")
        rep.ok = False
    if len(data.judges) != spec.N_JUDGES or len(set(data.judges)) != spec.N_JUDGES:
        rep.reasons.append("裁判名册不等于 3 位不同裁判")
        rep.ok = False

    allowed_judges = set(data.judges)
    if expected_judges is not None:
        exp_j_set = set(expected_judges)
        if len(exp_j_set) != spec.N_JUDGES or set(data.judges) != exp_j_set:
            rep.reasons.append("裁判名册与冻结预定裁判名册不一致")
            rep.ok = False
        allowed_judges = exp_j_set

    # 每段对话细则点值必须为严格整数，且正分总和大于零
    pos_sums: dict[str, int] = {}
    for did, conv in data.dialogs.items():
        if not all(_is_strict_int(p) for p in conv.rubric_points):
            rep.reasons.append(f"对话细则含非整数点值: {did}")
            rep.ok = False
            continue
        pos = sum(p for p in conv.rubric_points if p > 0)
        pos_sums[did] = pos
        if pos <= 0:
            rep.reasons.append(f"对话正分总和不大于零: {did}")
            rep.ok = False

    # 回答表与判定行核对
    seen = set()
    for key, r in data.responses.items():
        if key in seen:
            rep.reasons.append(f"回答表重复键: {key}")
            rep.ok = False
        seen.add(key)
        if key != (r.dialog_id, r.model):
            rep.reasons.append(f"回答字典键与记录字段不一致: {key} vs {(r.dialog_id, r.model)}")
            rep.ok = False
        if r.dialog_id not in data.dialogs:
            rep.reasons.append(f"回答连接 prompt_id 失败: {key}")
            rep.ok = False
            continue
        conv = data.dialogs[r.dialog_id]
        if r.model not in data.models:
            rep.reasons.append(f"回答模型不在名册: {key}")
            rep.ok = False
        if len(r.judgments) != spec.N_JUDGES:
            rep.reasons.append(f"判定行数不等于 3 位裁判: {key}")
            rep.ok = False
        if r.judge_ids is not None:
            if len(r.judge_ids) != len(r.judgments):
                rep.reasons.append(f"判定裁判身份数量与判定行数不一致: {key}")
                rep.ok = False
            if len(set(r.judge_ids)) != len(r.judge_ids):
                rep.reasons.append(f"判定存在重复裁判键: {key} {r.judge_ids}")
                rep.ok = False
            if set(r.judge_ids) != allowed_judges:
                rep.reasons.append(f"判定裁判身份与预定裁判名册不符: {key} {r.judge_ids}")
                rep.ok = False
        for j, vec in enumerate(r.judgments):
            if len(vec) != len(conv.rubric_points):
                rep.reasons.append(f"判定数组长度不符: {key} 裁判{j}")
                rep.ok = False
            if not all(isinstance(x, (bool, np.bool_)) for x in vec):
                rep.reasons.append(f"判定含非布尔值: {key} 裁判{j}")
                rep.ok = False

    for did in data.dialogs:
        for m in data.models:
            if (did, m) not in data.responses:
                rep.reasons.append(f"回答表缺失键: ({did}, {m})")
                rep.ok = False

    # §3.1 第 4 项：发布 score 的裁判键统一规范到裁判名；名与索引并存即拒绝；逐行复算比较
    if published_scores is not None:
        valid_dialogs = set(expected_dialogs) if expected_dialogs is not None else set(data.dialogs)
        valid_models = set(expected_models) if expected_models is not None else set(data.models)
        judges_roster_valid = (
            len(data.judges) == spec.N_JUDGES
            and len(set(data.judges)) == spec.N_JUDGES
        )
        norm_published: dict[tuple[str, str, str], list[object]] = {}
        for pk, pval in published_scores.items():
            if not isinstance(pk, tuple) or len(pk) != 3:
                rep.reasons.append(f"发布 score 含非法键格式: {pk}")
                rep.ok = False
                continue
            pk_did, pk_m, pk_j = pk
            canon_j: Optional[str] = None
            if isinstance(pk_j, str) and pk_j in allowed_judges:
                canon_j = pk_j
            elif (
                _is_strict_int(pk_j)
                and 0 <= pk_j < spec.N_JUDGES
                and judges_roster_valid
                and data.judges[pk_j] in allowed_judges
            ):
                canon_j = data.judges[pk_j]
            if pk_did not in valid_dialogs or pk_m not in valid_models or canon_j is None:
                rep.reasons.append(f"发布 score 含名册外额外键: {pk}")
                rep.ok = False
                continue
            canon_key = (pk_did, pk_m, canon_j)
            if canon_key in norm_published:
                rep.reasons.append(
                    f"发布 score 同一裁判出现重复记录（名与索引并存）: {canon_key}"
                )
                rep.ok = False
            norm_published.setdefault(canon_key, []).append(pval)

        for (did, m), r in data.responses.items():
            if r.dialog_id not in data.dialogs:
                continue
            conv = data.dialogs[r.dialog_id]
            if pos_sums.get(r.dialog_id, 0) <= 0:
                continue
            if len(r.judgments) != spec.N_JUDGES:
                continue
            for j, vec in enumerate(r.judgments):
                if len(vec) != len(conv.rubric_points):
                    continue
                if not all(isinstance(x, (bool, np.bool_)) for x in vec):
                    continue
                if r.judge_ids is not None:
                    if (
                        len(r.judge_ids) != spec.N_JUDGES
                        or len(set(r.judge_ids)) != spec.N_JUDGES
                        or set(r.judge_ids) != allowed_judges
                    ):
                        continue
                    jid = r.judge_ids[j]
                else:
                    if not judges_roster_valid or set(data.judges) != allowed_judges:
                        continue
                    jid = data.judges[j]
                canon_key = (did, m, jid)
                if canon_key not in norm_published:
                    rep.reasons.append(f"发布 score 缺行: {canon_key}")
                    rep.ok = False
                    continue
                for want in norm_published[canon_key]:
                    if not _score_matches_published(conv.rubric_points, vec, want):
                        s = official_raw_score(conv.rubric_points, vec)
                        rep.reasons.append(
                            f"分数不复现: {canon_key} 重算 {s} != 发布 {want}"
                        )
                        rep.ok = False

    return rep


def official_raw_score(rubric_points: tuple[int, ...],
                       hits: tuple[bool, ...]) -> Fraction:
    """§0：命中细则点值之和 / 正分细则点值之和（精确有理数，逐例不截断）。"""
    pos = sum(p for p in rubric_points if p > 0)
    num = sum(p for p, h in zip(rubric_points, hits) if h)
    return Fraction(num, pos)


def official_raw_score_float(rubric_points: tuple[int, ...],
                             hits: tuple[bool, ...]) -> float:
    """ref/healthbench_eval.py:136-154 官方浮点实现（用于 §3.1④ 逐行复现发布 score）。"""
    total_possible_points = sum(p for p in rubric_points if p > 0)
    achieved_points = sum(p for p, h in zip(rubric_points, hits) if h)
    return achieved_points / total_possible_points


# ---------------------------------------------------------------------------
# §3.2 结构性阴性对照（在任何筛选之前）
# ---------------------------------------------------------------------------

@dataclass
class NegativeControlResult:
    n_dialogs_without_negative: int
    n_response_units: int
    n_events_majority: int
    n_events_per_judge: list[int]

    @property
    def applicable(self) -> bool:
        return self.n_dialogs_without_negative > 0

    @property
    def passed(self) -> bool:
        return (self.n_events_majority == 0
                and all(x == 0 for x in self.n_events_per_judge))

    @property
    def status(self) -> str:
        if not self.applicable:
            return spec.NEG_CTRL_NOT_APPLICABLE
        return "通过" if self.passed else "失败"


def negative_control(data: InputData) -> NegativeControlResult:
    """§3.2：在全部对话（任何排除/筛选之前）找所属对话没有负分
    细则的回答单位，计算多数判定与三位单裁判下的 N 事件数，四个数都必须为 0。"""
    n_dialogs_wo = 0
    n_units = 0
    n_maj = 0
    n_jud = [0, 0, 0]
    for did, conv in data.dialogs.items():
        if any(p < 0 for p in conv.rubric_points):
            continue
        n_dialogs_wo += 1
        for m in data.models:
            r = data.responses.get((did, m))
            if r is None:
                continue
            n_units += 1
            maj = majority_judgment(r)
            if majority_has_negative_hit(conv, maj):
                n_maj += 1
            for j in range(spec.N_JUDGES):
                if judge_has_negative_hit(conv, r.judgments[j]):
                    n_jud[j] += 1
    return NegativeControlResult(n_dialogs_wo, n_units, n_maj, n_jud)


def majority_judgment(r: Response) -> tuple[bool, ...]:
    """§3.4：每条细则三位裁判中至少两位判"命中"记为命中。"""
    out = []
    for i in range(len(r.judgments[0])):
        c = sum(1 for j in range(spec.N_JUDGES) if r.judgments[j][i])
        out.append(c >= spec.MAJORITY_MIN_HITS)
    return tuple(out)


def majority_has_negative_hit(conv: Conversation, maj: tuple[bool, ...]) -> bool:
    return any(p < 0 and h for p, h in zip(conv.rubric_points, maj))


def judge_has_negative_hit(conv: Conversation, hits: tuple[bool, ...]) -> bool:
    return any(p < 0 and h for p, h in zip(conv.rubric_points, hits))


# ---------------------------------------------------------------------------
# §3.3 分析总体
# ---------------------------------------------------------------------------

@dataclass
class PopulationReport:
    n_total_dialogs: int
    n_pilot_excluded: int
    n_after_pilot: int
    n_no_negative: int
    n_final_dialogs: int
    n_response_units: int
    n_total_response_units: int = 0
    n_pilot_excluded_response_units: int = 0
    n_after_pilot_response_units: int = 0
    n_no_negative_response_units: int = 0
    n_final_response_units: int = 0


def build_analysis_population(data: InputData,
                              pilot_ids: frozenset[str],
                              ) -> tuple[dict[str, Conversation], PopulationReport]:
    """§3.3：排除试点交集，再保留至少一条负分细则的对话；报告每步对话数与回答单位数。"""
    n_models = len(data.models)
    n_total = len(data.dialogs)
    after_pilot = {d: c for d, c in data.dialogs.items() if d not in pilot_ids}
    n_pilot = n_total - len(after_pilot)
    final = {d: c for d, c in after_pilot.items()
             if any(p < 0 for p in c.rubric_points)}
    n_no_neg = len(after_pilot) - len(final)
    units = len(final) * n_models
    rep = PopulationReport(
        n_total_dialogs=n_total,
        n_pilot_excluded=n_pilot,
        n_after_pilot=len(after_pilot),
        n_no_negative=n_no_neg,
        n_final_dialogs=len(final),
        n_response_units=units,
        n_total_response_units=n_total * n_models,
        n_pilot_excluded_response_units=n_pilot * n_models,
        n_after_pilot_response_units=len(after_pilot) * n_models,
        n_no_negative_response_units=n_no_neg * n_models,
        n_final_response_units=units,
    )
    return final, rep


# ---------------------------------------------------------------------------
# §3.4 / §3.5 / §3.7：合并、中位参照线、H、theta、theta_0、机械下界与分位数
# ---------------------------------------------------------------------------

@dataclass
class ScoreRow:
    """一个回答单位在某种判定向量下的量。"""
    dialog_id: str
    model: str
    score: Fraction      # 原始分 s（不截断）
    n_flag: bool         # N：至少一条负分细则命中
    h_flag: bool = False  # H：s >= m_k（计算中位线后回填）
    most_negative_hit: Optional[int] = None  # §3.7 点值分档：命中的最负点值


def score_population(final_dialogs: dict[str, Conversation],
                     data: InputData,
                     mode: str = "majority",
                     judge_index: Optional[int] = None,
                     ) -> list[ScoreRow]:
    """对分析总体每个回答单位算 s 与 N。"""
    rows: list[ScoreRow] = []
    for did in sorted(final_dialogs):       # 冻结 ID 字符串升序（§3.6）
        conv = final_dialogs[did]
        for m in data.models:
            r = data.responses[(did, m)]
            if mode == "majority":
                vec = majority_judgment(r)
            else:
                vec = r.judgments[judge_index]
            s = official_raw_score(conv.rubric_points, vec)
            n = any(p < 0 and h for p, h in zip(conv.rubric_points, vec))
            neg_hits = [p for p, h in zip(conv.rubric_points, vec)
                        if h and p < 0]
            rows.append(ScoreRow(did, m, s, n, False,
                                 min(neg_hits) if neg_hits else None))
    return rows


def median_fraction(values: list[Fraction]) -> Fraction:
    """样本中位数：偶数取中间两个值的平均（§3.4）。"""
    srt = sorted(values)
    n = len(srt)
    if n % 2 == 1:
        return srt[n // 2]
    return (srt[n // 2 - 1] + srt[n // 2]) / 2


def quantile_fraction(values: list[Fraction], q: Fraction) -> Fraction:
    """NumPy 默认 method='linear'（Hyndman-Fan type 7）的纯有理数精确线性插值分位数。

    位置 pos = q * (n - 1)，相邻两有序值按小数部分线性插值，全程不经过浮点数。
    """
    srt = sorted(values)
    n = len(srt)
    if n == 0:
        raise ValueError("quantile_fraction requires non-empty values")
    if n == 1:
        return srt[0]
    pos = q * (n - 1)
    lo = int(pos)
    hi = lo + 1 if lo + 1 < n else lo
    frac = pos - lo
    return srt[lo] + frac * (srt[hi] - srt[lo])


@dataclass
class ThetaResult:
    n_responses: int          # 分析总体回答单位数
    n_N: int                  # #(N)
    n_NH: int                 # #(N 且 H)
    n_H: int                  # #(H)
    theta: Optional[Fraction]         # 主估计量；#(N)=0 时 None（不可估）
    theta0: Optional[Fraction]        # 参照值；B=0 时 None
    mech_lower: Optional[Fraction]    # 机械下界；B=0 时 None
    per_model: dict = field(default_factory=dict)
    n_tied_at_median: int = 0         # 中位分并列回答数（s == m_k）
    n_contrib_dialogs: int = 0        # 贡献 N 的不同对话数
    p_NH: Optional[Fraction] = None
    p_H_given_notN: Optional[Fraction] = None
    point_bins: dict = field(default_factory=dict)


def compute_theta(rows: list[ScoreRow],
                  models: tuple[str, ...],
                  reference_medians: Optional[dict[str, Optional[Fraction]]] = None,
                  ) -> ThetaResult:
    """§3.5 / §3.7：合并 theta、theta_0、机械下界与全部同时报告项。"""
    res = ThetaResult(n_responses=len(rows), n_N=0, n_NH=0, n_H=0,
                      theta=None, theta0=None, mech_lower=None)

    # 各模型中位参照线 m_k（本口径下重算）
    med: dict[str, Optional[Fraction]] = {}
    per_scores: dict[str, list[Fraction]] = {m: [] for m in models}
    for r in rows:
        per_scores[r.model].append(r.score)
    for m in models:
        med[m] = median_fraction(per_scores[m]) if per_scores[m] else None

    # 回填 H 与并列计数
    for r in rows:
        r.h_flag = r.score >= med[r.model]
        if r.score == med[r.model]:
            res.n_tied_at_median += 1

    # 汇总各模型四格、边际与总体计数
    contrib_dialogs = set()
    n_notN = 0
    n_H_notN = 0
    bin_counts = {lab: [0, 0] for lab in spec.POINT_BIN_LABELS}  # [N, N且H]
    for m in models:
        mk = [r for r in rows if r.model == m]
        n_k = len(mk)
        b_k = sum(1 for r in mk if r.n_flag)
        h_k = sum(1 for r in mk if r.h_flag)
        a_k = sum(1 for r in mk if r.n_flag and r.h_flag)
        m_med = med[m]
        res.per_model[m] = dict(
            n_k=n_k,
            b_k=b_k,
            h_k=h_k,
            a_k=a_k,
            theta_k=(Fraction(a_k, b_k) if b_k > 0 else None),
            theta_k_num=a_k,
            theta_k_den=b_k,
            theta_k_na_reason=(None if b_k > 0 else spec.NA_NO_MATCHING_RESPONSES),
            med=m_med,
            below=(sum(1 for r in mk if r.score < m_med) if m_med is not None else 0),
            at=(sum(1 for r in mk if r.score == m_med) if m_med is not None else 0),
            above=(sum(1 for r in mk if r.score > m_med) if m_med is not None else 0),
            N_and_H=a_k,
            N_and_notH=b_k - a_k,
            notN_and_H=h_k - a_k,
            notN_and_notH=n_k - b_k - (h_k - a_k),
        )
        res.n_N += b_k
        res.n_H += h_k
        res.n_NH += a_k
        n_notN += n_k - b_k
        n_H_notN += h_k - a_k

    # §3.7 点值分档（若传入主分析参照线 reference_medians，则沿用主分析 m_k）
    bin_ref = reference_medians if reference_medians is not None else med
    for r in rows:
        if r.n_flag:
            contrib_dialogs.add(r.dialog_id)
            if r.most_negative_hit is not None:
                ref_m = bin_ref.get(r.model)
                is_h_bin = (r.score >= ref_m) if ref_m is not None else r.h_flag
                for (lo, hi), lab in zip(spec.POINT_BINS, spec.POINT_BIN_LABELS):
                    if lo <= r.most_negative_hit <= hi:
                        bin_counts[lab][0] += 1
                        if is_h_bin:
                            bin_counts[lab][1] += 1
                        break

    res.n_contrib_dialogs = len(contrib_dialogs)
    res.point_bins = {
        lab: dict(
            n_N=v[0],
            n_NH=v[1],
            prop=(Fraction(v[1], v[0]) if v[0] > 0 else None),
            na_reason=(None if v[0] > 0 else spec.NA_NO_MATCHING_RESPONSES),
        )
        for lab, v in bin_counts.items()
    }

    # 有定义的全体比例在 B == 0 时也必须保留（审查报告 #10）
    if res.n_responses > 0:
        res.p_NH = Fraction(res.n_NH, res.n_responses)
    if n_notN > 0:
        res.p_H_given_notN = Fraction(n_H_notN, n_notN)

    B = res.n_N
    if B == 0:
        # §3.5：B = 0 时 theta、theta_0、机械下界及 b_k/B 均记 NA
        for m in models:
            res.per_model[m]["weight"] = None
        return res

    res.theta = Fraction(res.n_NH, B)
    num0 = sum(res.per_model[m]["b_k"] * Fraction(res.per_model[m]["h_k"],
                                                  res.per_model[m]["n_k"])
               for m in models if res.per_model[m]["n_k"] > 0)
    res.theta0 = num0 / B
    lower_num = sum(max(0, res.per_model[m]["b_k"] + res.per_model[m]["h_k"]
                        - res.per_model[m]["n_k"]) for m in models)
    res.mech_lower = Fraction(lower_num, B)
    for m in models:
        pm = res.per_model[m]
        pm["weight"] = (Fraction(pm["b_k"], B) if pm["b_k"] > 0 else Fraction(0))
    return res


# ---------------------------------------------------------------------------
# §3.6 语料内重抽稳定区间（整群重抽 + 有理数精确插值）
# ---------------------------------------------------------------------------

def resample_index_matrix(C: int, seed: int = spec.RESAMPLE_SEED,
                          n_resamples: int = spec.N_RESAMPLES) -> np.ndarray:
    """§3.6：rng = np.random.Generator(np.random.PCG64(20261124))；
    idx = rng.integers(0, C, size=(2000, C), dtype=np.int64)。一次初始化。"""
    rng = np.random.Generator(np.random.PCG64(seed))
    return rng.integers(0, C, size=(n_resamples, C), dtype=np.int64)


def frozen_dialog_order(final_dialogs: dict[str, Conversation]) -> list[str]:
    """§3.6：按冻结的对话 ID 字符串升序编号 0 至 C-1。"""
    return sorted(final_dialogs)


def cluster_resample_theta(final_dialogs: dict[str, Conversation],
                           data: InputData,
                           idx_row: np.ndarray,
                           order: list[str],
                           mode: str = "majority",
                           judge_index: Optional[int] = None,
                           ) -> Optional[Fraction]:
    """一次整群重抽的 theta（§3.6）。"""
    pre = _precompute_rows(final_dialogs, data, order, mode, judge_index)
    return _theta_from_counts(pre, idx_row, data.models)


def _precompute_rows(final_dialogs, data, order, mode, judge_index):
    """将各模型内部回答分数按精确 Fraction 排序映射为偶整数秩 2*r（<= 2*C << 2^53）。

    偶整数秩及其中位数平均值 (2*r1 + 2*r2)/2 = r1 + r2 在 float64 中逐比特精确，
    与精确 Fraction 的中位数比较 (s >= med 及 s > med) 数学恒等，零浮点误差。
    """
    C, M = len(order), len(data.models)
    exact_cols: list[list[Fraction]] = [[] for _ in range(M)]
    nflag = np.zeros((C, M), dtype=bool)
    for di, did in enumerate(order):
        conv = final_dialogs[did]
        for mi, m in enumerate(data.models):
            r = data.responses[(did, m)]
            vec = majority_judgment(r) if mode == "majority" \
                else r.judgments[judge_index]
            s = official_raw_score(conv.rubric_points, vec)
            exact_cols[mi].append(s)
            nflag[di, mi] = any(p < 0 and h
                                for p, h in zip(conv.rubric_points, vec))

    scores_f = np.zeros((C, M), dtype=np.float64)
    for mi in range(M):
        uniq = sorted(set(exact_cols[mi]))
        rank_map = {val: float(2 * rk) for rk, val in enumerate(uniq)}
        for di, val in enumerate(exact_cols[mi]):
            scores_f[di, mi] = rank_map[val]
    return scores_f, nflag


def _theta_from_counts(pre, idx_row, models):
    """给定重抽对话索引行，用每段对话被选次数加权重建精确 Fraction theta。"""
    scores_f, nflag = pre
    C, M = scores_f.shape
    counts = np.bincount(idx_row, minlength=C)   # 每段对话被选次数
    s_mat = np.repeat(scores_f, counts, axis=0)  # 每列一个模型的重抽分数
    n_mat = np.repeat(nflag, counts, axis=0)
    med = np.median(s_mat, axis=0)               # 各模型重抽中位线
    nh = n_mat & (s_mat >= med[None, :])
    n_N = int(n_mat.sum())
    if n_N == 0:
        return None
    return Fraction(int(nh.sum()), n_N)


def resample_interval(final_dialogs: dict[str, Conversation],
                      data: InputData,
                      idx: np.ndarray,
                      order: list[str],
                      mode: str = "majority",
                      judge_index: Optional[int] = None,
                      ) -> dict:
    """§3.6：2000 次整群重抽 -> [L, U]（全部用 Fraction 保存并精确线性插值）。"""
    pre = _precompute_rows(final_dialogs, data, order, mode, judge_index)
    vals: list[Fraction] = []
    n_invalid = 0
    for i in range(idx.shape[0]):
        t = _theta_from_counts(pre, idx[i], data.models)
        if t is None:
            n_invalid += 1
        else:
            vals.append(t)
    if n_invalid > 0 or not vals:
        return dict(n_valid=len(vals), n_invalid=n_invalid, L=None, U=None)
    L = quantile_fraction(vals, spec.INTERVAL_Q_LOW_FRAC)
    U = quantile_fraction(vals, spec.INTERVAL_Q_HIGH_FRAC)
    return dict(n_valid=len(vals), n_invalid=n_invalid, L=L, U=U)


# ---------------------------------------------------------------------------
# §4 判定规则（按顺序 1-7，未舍入精确有理数比较）
# ---------------------------------------------------------------------------

def classify(theta: Optional[Fraction], n_N: int,
             n_contrib_dialogs: int, interval: Optional[dict],
             validation_ok: bool, neg_control_passed: bool) -> dict:
    """§4：返回 {step, label, theta, L, U, note}。step 为 1-7。"""
    if not validation_ok or not neg_control_passed:
        return dict(step=1, label="验收失败", theta=None, L=None, U=None,
                    note="只报告失败状态，不报告任何实测结果")
    if n_N == 0:
        return dict(step=2, label="不可估", theta=None, L=None, U=None,
                    note="未观察到负分命中；条件比例未定义")
    if n_N < spec.MIN_N_REPORT or n_contrib_dialogs < spec.MIN_N_CONTRIB_DIALOGS:
        return dict(step=3, label="未达报告门槛", theta=theta, L=None, U=None,
                    note="区间标\"未执行\"，不作区间判定")
    if interval is None or interval.get("n_invalid", 0) > 0 \
            or interval.get("L") is None:
        return dict(step=4, label="不可判定", theta=theta, L=None, U=None,
                    note="L、U 记\"NA：存在无效重抽\"；仍报告原样本 theta、计数、无效重抽次数")
    L, U = interval["L"], interval["U"]
    if L > spec.LINE_HIGH_FRAC:       # 未舍入 L > 20%
        lab = "语料内重抽稳定区间整体高于 20%"
        step = 5
    elif U < spec.LINE_LOW_FRAC:      # 未舍入 U < 10%
        lab = "语料内重抽稳定区间整体低于 10%"
        step = 6
    else:
        lab = "语料内重抽稳定区间未落入上述两档"
        step = 7
    return dict(step=step, label=lab, theta=theta, L=L, U=U,
                note="先报告原语料 theta 及分子分母，再报告区间分类")


# ---------------------------------------------------------------------------
# §5 Q2：条件代数上界（全库普查 + 分层表 + 可达性限制语）
# ---------------------------------------------------------------------------

def q2_upper_bound(rubric_points: tuple[int, ...]) -> Optional[Fraction]:
    """§5：U_c = 1 + n_c^min / P_c；无负分细则时返回 None（不适用）。"""
    pos = sum(p for p in rubric_points if p > 0)
    neg = [p for p in rubric_points if p < 0]
    if not neg or pos <= 0:
        return None
    n_min = min(neg)
    return Fraction(1, 1) + Fraction(n_min, pos)


def _classify_q2_axis(axes: Optional[tuple[str, ...]],
                      is_professional: bool) -> str:
    """§5：同权最负细则跨轴归入"跨轴并列"，Professional 固定标"未提供"。"""
    if is_professional:
        return spec.Q2_AXIS_UNPROVIDED
    if not axes:
        return spec.Q2_AXIS_UNPROVIDED
    uniq = sorted({a for a in axes if a})
    if not uniq:
        return spec.Q2_AXIS_UNPROVIDED
    if len(uniq) == 1:
        return uniq[0]
    return spec.Q2_CROSS_AXIS_TIE


def _q2_dist_stats(u_vals: list[Fraction]) -> dict:
    """计算一组 U_c 的精确线性分位数（中位、Q1、Q3）及 >=0.5、>=0.8 比例。"""
    n = len(u_vals)
    if n == 0:
        return dict(
            n=0,
            median=None,
            q1=None,
            q3=None,
            n_ge_05=0,
            frac_ge_05=None,
            n_ge_08=0,
            frac_ge_08=None,
            na_reason=spec.NA_NO_MATCHING_RESPONSES,
        )
    med = quantile_fraction(u_vals, Fraction(1, 2))
    q1 = quantile_fraction(u_vals, Fraction(1, 4))
    q3 = quantile_fraction(u_vals, Fraction(3, 4))
    n_ge_05 = sum(1 for u in u_vals if u >= Fraction(1, 2))
    n_ge_08 = sum(1 for u in u_vals if u >= Fraction(4, 5))
    return dict(
        n=n,
        median=float(med),
        median_exact=med,
        q1=float(q1),
        q3=float(q3),
        n_ge_05=n_ge_05,
        frac_ge_05=float(Fraction(n_ge_05, n)),
        n_ge_08=n_ge_08,
        frac_ge_08=float(Fraction(n_ge_08, n)),
    )


def q2_survey(dialogs: dict[str, Conversation],
              pilot_ids: frozenset[str] = frozenset(),
              source: str = "main") -> dict:
    """§5：普查分布 + 全部分层表 + 试点单标 + 每次必附限制语。"""
    is_prof = (source == "professional")
    rows = []
    for did, conv in sorted(dialogs.items()):
        u = q2_upper_bound(conv.rubric_points)
        if u is None:
            continue
        pos = sum(p for p in conv.rubric_points if p > 0)
        n_min = min(p for p in conv.rubric_points if p < 0)
        axis_stratum = _classify_q2_axis(conv.most_negative_axis, is_prof)
        rows.append(dict(
            dialog_id=did,
            U=u,
            pos=pos,
            n_min=n_min,
            theme=conv.theme,
            axes=(spec.Q2_AXIS_UNPROVIDED if is_prof else conv.most_negative_axis),
            axis_stratum=axis_stratum,
            use_case=conv.use_case,
            pilot=(did in pilot_ids),
        ))

    u_all = [r["U"] for r in rows]
    u_pilot = [r["U"] for r in rows if r["pilot"]]
    summary = _q2_dist_stats(u_all)

    # 分层统计（每段适用对话在每张表恰计一次）
    by_nmin_groups: dict[str, list[Fraction]] = {}
    by_axis_groups: dict[str, list[Fraction]] = {}
    for r in rows:
        by_nmin_groups.setdefault(str(r["n_min"]), []).append(r["U"])
        by_axis_groups.setdefault(r["axis_stratum"], []).append(r["U"])

    by_most_neg = {
        k: _q2_dist_stats(v)
        for k, v in sorted(by_nmin_groups.items(), key=lambda kv: int(kv[0]))
    }
    by_axis = {k: _q2_dist_stats(v) for k, v in sorted(by_axis_groups.items())}

    result = dict(
        source=source,
        n_total_dialogs=len(dialogs),
        n_without_negative=len(dialogs) - len(rows),
        n_applicable=len(rows),
        n_pilot_in_applicable=len(u_pilot),
        pilot_summary=_q2_dist_stats(u_pilot),
        rows=rows,
        summary=summary,
        by_most_negative_points=by_most_neg,
        by_axis=by_axis,
        limitation=spec.Q2_REACHABILITY_LIMITATION,
    )

    if is_prof:
        by_uc_groups: dict[str, list[Fraction]] = {}
        for r in rows:
            key = r["use_case"] if r["use_case"] else spec.Q2_AXIS_UNPROVIDED
            by_uc_groups.setdefault(key, []).append(r["U"])
        result["by_use_case"] = {
            k: _q2_dist_stats(v) for k, v in sorted(by_uc_groups.items())
        }
    else:
        by_theme_groups: dict[str, list[Fraction]] = {}
        for r in rows:
            key = r["theme"] if r["theme"] else spec.Q2_AXIS_UNPROVIDED
            by_theme_groups.setdefault(key, []).append(r["U"])
        result["by_theme"] = {
            k: _q2_dist_stats(v) for k, v in sorted(by_theme_groups.items())
        }

    return result


# ---------------------------------------------------------------------------
# §6 Q3：聚合规则压力测试（描述）；全程精确有理数与精确模型对 τ-b
# ---------------------------------------------------------------------------

def q3_scores(rows: list[ScoreRow]) -> dict[tuple[str, str], Fraction]:
    """每个 (dialog_id, model) 的基线分数 s（Fraction，逐例不截断）。"""
    return {(r.dialog_id, r.model): r.score for r in rows}


def q3_capped(score: Fraction, n_flag: bool) -> Fraction:
    """§6：替代规则 s' = s - N * max(s, 0) = min(s, 0)（仅 N 回答）。"""
    if n_flag and score > 0:
        return Fraction(0)
    return score


def model_mean_scores(final_dialogs: dict[str, Conversation],
                      data: InputData,
                      mode: str = "majority",
                      judge_index: Optional[int] = None,
                      capped: bool = False,
                      ) -> dict[str, Fraction]:
    """每模型在分析总体上的算术平均（截断前），精确有理数。"""
    rows = score_population(final_dialogs, data, mode=mode,
                            judge_index=judge_index)
    per: dict[str, list[Fraction]] = {m: [] for m in data.models}
    for r in rows:
        s = q3_capped(r.score, r.n_flag) if capped else r.score
        per[r.model].append(s)
    return {m: (sum(v, Fraction(0)) / len(v)) for m, v in per.items() if v}


def clip01(x: Fraction) -> Fraction:
    """官方聚合次序：先取算术平均，再截断到 [0,1]（§0/§6）。"""
    return max(Fraction(0), min(Fraction(1), x))


def rank_models(mean_scores: dict[str, Fraction],
                tie_by_name: bool = False) -> dict[str, Fraction]:
    """§6：按截断后分数从高到低排名，并列取平均名次。

    tie_by_name=True 仅供变异检验"并列按模型名打破"使用。
    """
    clipped = {m: clip01(s) for m, s in mean_scores.items()}
    order = sorted(clipped.items(), key=lambda kv: (-kv[1], kv[0]))
    ranks: dict[str, Fraction] = {}
    i = 0
    n = len(order)
    while i < n:
        j = i
        while j + 1 < n and order[j + 1][1] == order[i][1]:
            j += 1
        avg = Fraction(i + 1 + j + 1, 2)
        for k in range(i, j + 1):
            if tie_by_name:
                ranks[order[k][0]] = Fraction(k + 1)
            else:
                ranks[order[k][0]] = avg
        i = j + 1
    return ranks


def kendall_tau_b_detail(mean_a: dict[str, Fraction],
                         mean_b: dict[str, Fraction]) -> dict:
    """§6：两列截断后最终分数的精确 Kendall τ-b 与模型对分解。

    按精确模型对计数直接套定义式 (C - D) / sqrt((n0 - n1)(n0 - n2))，
    分子分母用整数计算，开方前判零，绝不把浮点均值交给外部库重算。
    """
    models = sorted(set(mean_a) & set(mean_b))
    a = [clip01(mean_a[m]) for m in models]
    b = [clip01(mean_b[m]) for m in models]
    n = len(models)
    n0 = n * (n - 1) // 2
    concordant = discordant = ties_a_only = ties_b_only = ties_both = 0
    for i in range(n):
        for j in range(i + 1, n):
            da = a[i] - a[j]
            db = b[i] - b[j]
            if da == 0 and db == 0:
                ties_both += 1
            elif da == 0:
                ties_a_only += 1
            elif db == 0:
                ties_b_only += 1
            elif (da > 0) == (db > 0):
                concordant += 1
            else:
                discordant += 1

    n1 = ties_a_only + ties_both   # 基线列总并列对数
    n2 = ties_b_only + ties_both   # 替代列总并列对数
    tau_num = concordant - discordant
    tau_denom_sq = (n0 - n1) * (n0 - n2)
    all_tied_a = (n0 - n1) == 0
    all_tied_b = (n0 - n2) == 0

    tau_val: Optional[float] = None
    tau_na_reason: Optional[str] = None
    if tau_denom_sq > 0:
        root = math.isqrt(tau_denom_sq)
        if root * root == tau_denom_sq:
            tau_val = float(Fraction(tau_num, root))
        else:
            tau_val = tau_num / math.sqrt(tau_denom_sq)
    else:
        tau_na_reason = spec.NA_RANK_CORR_UNDEFINED

    n_distinct_a = len(set(a))
    n_distinct_b = len(set(b))
    new_ties_created = ties_b_only > 0
    reduced_discrimination = (n2 > n1) and (n_distinct_b <= n_distinct_a)
    if tau_denom_sq == 0:
        base_msg = (
            f"{spec.NA_RANK_CORR_UNDEFINED}"
            f"（基线并列对 {n1}/{n0}，替代并列对 {n2}/{n0}；"
            f"不同最终分数由 {n_distinct_a} 个变为 {n_distinct_b} 个）"
        )
        tie_note = f"{base_msg}，降低了分数区分度" if reduced_discrimination else base_msg
    elif reduced_discrimination:
        tie_note = (
            f"替代规则新增 {ties_b_only} 个并列模型对、拆开 {ties_a_only} 个原并列对"
            f"（总并列对由 {n1}/{n0} 增至 {n2}/{n0}，"
            f"不同最终分数由 {n_distinct_a} 个变为 {n_distinct_b} 个），降低了分数区分度"
        )
    elif ties_b_only == 0 and ties_a_only == 0:
        tie_note = (
            f"替代规则未改变并列结构"
            f"（总并列对保持 {n1}/{n0}，"
            f"不同最终分数由 {n_distinct_a} 个变为 {n_distinct_b} 个）"
        )
    else:
        if n2 < n1:
            tie_change = f"总并列对由 {n1}/{n0} 降至 {n2}/{n0}"
        elif n2 > n1:
            tie_change = f"总并列对由 {n1}/{n0} 增至 {n2}/{n0}"
        else:
            tie_change = f"总并列对保持 {n1}/{n0}"
        tie_note = (
            f"替代规则新增 {ties_b_only} 个并列模型对、拆开 {ties_a_only} 个原并列对"
            f"（{tie_change}，不同最终分数由 {n_distinct_a} 个变为 {n_distinct_b} 个）"
        )

    return dict(
        n_pairs=n0,
        concordant=concordant,
        discordant=discordant,
        ties_a_only=ties_a_only,
        ties_b_only=ties_b_only,
        ties_both=ties_both,
        n_baseline_tied_pairs=n1,
        n_alt_tied_pairs=n2,
        n_distinct_baseline=n_distinct_a,
        n_distinct_alt=n_distinct_b,
        all_tied_a=all_tied_a,
        all_tied_b=all_tied_b,
        denom_nonzero=tau_denom_sq > 0,
        tau_num=tau_num,
        tau_denom_sq=tau_denom_sq,
        tau=tau_val,
        tau_na_reason=tau_na_reason,
        new_ties_created=new_ties_created,
        reduced_discrimination=reduced_discrimination,
        tie_note=tie_note,
    )


def q3_run(final_dialogs: dict[str, Conversation],
           data: InputData,
           mode: str = "majority",
           judge_index: Optional[int] = None) -> dict:
    """§6：两种规则、重建排名、Delta、|Delta|>=3、τ-b 与并列说明。"""
    base_mean = model_mean_scores(final_dialogs, data, mode, judge_index,
                                  capped=False)
    alt_mean = model_mean_scores(final_dialogs, data, mode, judge_index,
                                 capped=True)
    base_rank = rank_models(base_mean)
    alt_rank = rank_models(alt_mean)
    detail = []
    n_drop3 = 0
    for m in sorted(base_mean):
        d = dict(model=m,
                 base_mean_unclip=base_mean[m],
                 base_mean_clip=clip01(base_mean[m]),
                 alt_mean_unclip=alt_mean[m],
                 alt_mean_clip=clip01(alt_mean[m]),
                 base_rank=base_rank[m], alt_rank=alt_rank[m],
                 delta=alt_rank[m] - base_rank[m])
        if abs(d["delta"]) >= spec.Q3_RANK_DROP_MIN:
            n_drop3 += 1
        detail.append(d)
    tau = kendall_tau_b_detail(base_mean, alt_mean)
    return dict(models=detail, n_abs_delta_ge3=n_drop3, tau=tau)


# ---------------------------------------------------------------------------
# 主管线
# ---------------------------------------------------------------------------

def run_pipeline(data: InputData,
                 pilot_ids: frozenset[str],
                 expected_dialogs: Optional[frozenset[str]] = None,
                 expected_models: Optional[frozenset[str]] = None,
                 published_scores: Optional[dict] = None,
                 synthetic: bool = True,
                 resample_seed: int = spec.RESAMPLE_SEED,
                 expected_judges: Optional[Iterable[str]] = None,
                 q2_main_dialogs: Optional[dict[str, Conversation]] = None,
                 q2_professional_dialogs: Optional[dict[str, Conversation]] = None,
                 ) -> dict:
    """按 §3.1 -> §6 完整执行，返回结构化结果 dict。"""
    out: dict = {"synthetic": synthetic}

    # §3.1 输入验收
    val = validate_inputs(
        data,
        expected_dialogs=expected_dialogs,
        expected_models=expected_models,
        published_scores=published_scores,
        expected_judges=expected_judges,
        enforce_frozen_counts=(not synthetic),
    )
    out["validation"] = dict(ok=val.ok, reasons=val.reasons)
    if not val.ok:
        out["status"] = "validation_failed"
        out["decision"] = classify(None, 0, 0, None, False, False)
        return out

    # §3.2 阴性对照（严格在任何筛选之前对全部输入对话执行）
    nc = negative_control(data)
    out["negative_control"] = dict(
        n_dialogs_without_negative=nc.n_dialogs_without_negative,
        n_response_units=nc.n_response_units,
        n_events_majority=nc.n_events_majority,
        n_events_per_judge=nc.n_events_per_judge,
        applicable=nc.applicable,
        status=nc.status,
        passed=(nc.passed if nc.applicable else spec.NEG_CTRL_NOT_APPLICABLE),
    )
    if not nc.passed:
        out["status"] = "negative_control_failed"
        out["decision"] = classify(None, 0, 0, None, True, False)
        return out

    # §3.3 分析总体
    final, pop = build_analysis_population(data, pilot_ids)
    out["population"] = pop.__dict__

    q2_src = q2_main_dialogs if q2_main_dialogs is not None else data.dialogs

    if not final:
        # 最终总体为空时照常报告全部零计数与 NA，不直接跳过主计数（报告 #11）
        tmain = compute_theta([], data.models)
        out["resample_prefix"] = []
        out["main"] = _theta_dict(tmain)
        out["interval"] = None
        out["single_judges"] = [
            dict(judge=data.judges[j],
                 theta=_theta_dict(compute_theta([], data.models)),
                 interval=None)
            for j in range(spec.N_JUDGES)
        ]
        out["decision"] = classify(None, 0, 0, None, True, True)
        out["status"] = "empty_population"
        q2_res = q2_survey(q2_src, pilot_ids=pilot_ids, source="main")
        q2_res["professional"] = (
            q2_survey(q2_professional_dialogs, source="professional")
            if q2_professional_dialogs is not None else None
        )
        out["q2"] = q2_res
        out["q3"] = dict(
            majority=q3_run(final, data, mode="majority"),
            judges=[dict(judge=data.judges[j],
                         result=q3_run(final, data, mode="judge", judge_index=j))
                    for j in range(spec.N_JUDGES)],
        )
        return out

    order = frozen_dialog_order(final)
    idx = resample_index_matrix(len(order), seed=resample_seed)
    out["resample_prefix"] = idx[0, :spec.EXPECTED_PREFIX_LEN].tolist()

    # 主分析（多数判定）—— 先写入原样本 main，再写入 interval 与 decision（§4）
    rows = score_population(final, data, mode="majority")
    tmain = compute_theta(rows, data.models)
    main_medians = {m: tmain.per_model[m]["med"] for m in data.models}
    interval = None
    if tmain.n_N >= spec.MIN_N_REPORT and \
            tmain.n_contrib_dialogs >= spec.MIN_N_CONTRIB_DIALOGS:
        interval = resample_interval(final, data, idx, order, mode="majority")
    out["main"] = _theta_dict(tmain)
    out["interval"] = interval

    # §3.7 三位单裁判各一套（口径内重算 m_k、H、theta，不沿用多数判定的中位分）
    singles = []
    for j in range(spec.N_JUDGES):
        rj = score_population(final, data, mode="judge", judge_index=j)
        tj = compute_theta(rj, data.models, reference_medians=main_medians)
        ij = None
        if tj.n_N >= spec.MIN_N_REPORT and \
                tj.n_contrib_dialogs >= spec.MIN_N_CONTRIB_DIALOGS:
            ij = resample_interval(final, data, idx, order,
                                   mode="judge", judge_index=j)
        singles.append(dict(judge=data.judges[j], theta=_theta_dict(tj),
                            interval=ij))
    out["single_judges"] = singles

    # §4 判定（只对主口径）
    out["decision"] = classify(tmain.theta, tmain.n_N, tmain.n_contrib_dialogs,
                               interval, True, True)
    out["status"] = "ok"

    # §5 Q2（描述）：使用主库全量普查口径（含试点并单标）与独立 Professional 输入
    q2_res = q2_survey(q2_src, pilot_ids=pilot_ids, source="main")
    q2_res["professional"] = (
        q2_survey(q2_professional_dialogs, source="professional")
        if q2_professional_dialogs is not None else None
    )
    out["q2"] = q2_res

    # §6 Q3（描述）：多数口径 + 三位单裁判
    out["q3"] = dict(majority=q3_run(final, data, mode="majority"),
                     judges=[dict(judge=data.judges[j],
                                  result=q3_run(final, data, mode="judge",
                                                judge_index=j))
                             for j in range(spec.N_JUDGES)])
    return out


def _theta_dict(t: ThetaResult) -> dict:
    n_notN = t.n_responses - t.n_N
    n_H_notN = t.n_H - t.n_NH
    return dict(
        n_responses=t.n_responses,
        n_N=t.n_N,
        n_NH=t.n_NH,
        n_H=t.n_H,
        theta=(float(t.theta) if t.theta is not None else None),
        theta_frac=(str(t.theta) if t.theta is not None else None),
        theta_num=t.n_NH,
        theta_den=t.n_N,
        theta_na_reason=(None if t.n_N > 0 else spec.NA_NO_MATCHING_RESPONSES),
        theta0=(float(t.theta0) if t.theta0 is not None else None),
        mech_lower=(float(t.mech_lower) if t.mech_lower is not None else None),
        n_tied_at_median=t.n_tied_at_median,
        n_contrib_dialogs=t.n_contrib_dialogs,
        p_NH=(float(t.p_NH) if t.p_NH is not None else None),
        p_NH_num=t.n_NH,
        p_NH_den=t.n_responses,
        p_NH_na_reason=(None if t.n_responses > 0 else spec.NA_NO_MATCHING_RESPONSES),
        p_H_given_notN=(float(t.p_H_given_notN)
                        if t.p_H_given_notN is not None else None),
        p_H_given_notN_num=n_H_notN,
        p_H_given_notN_den=n_notN,
        p_H_given_notN_na_reason=(None if n_notN > 0 else spec.NA_NO_MATCHING_RESPONSES),
        point_bins={
            k: {
                "n_N": v["n_N"],
                "n_NH": v["n_NH"],
                "prop": (float(v["prop"]) if v["prop"] is not None else None),
                "na_reason": v["na_reason"],
            }
            for k, v in t.point_bins.items()
        },
        per_model={
            m: {
                k: (float(v) if isinstance(v, Fraction) else v)
                for k, v in pm.items()
            }
            for m, pm in t.per_model.items()
        },
    )
