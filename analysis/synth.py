"""合成数据构造工具（仅测试与演示用，不接触真实数据）。

所有夹具只含虚构的对话 ID、模型名、裁判名和点值/判定，命名带
"syn_" 前缀以防与真实 ID 混淆。
"""

from __future__ import annotations

from fractions import Fraction
from typing import Optional

import numpy as np

import pipeline as pl
import spec


def make_conversation(dialog_id: str, points, theme=None,
                      axes=None, use_case=None) -> pl.Conversation:
    return pl.Conversation(dialog_id=dialog_id,
                           rubric_points=tuple(points),
                           theme=theme,
                           most_negative_axis=axes,
                           use_case=use_case)


def make_response(dialog_id: str, model: str,
                  judgments,
                  judge_ids: Optional[tuple[str, ...]] = None) -> pl.Response:
    """judgments: 3 个布尔序列（每位裁判一条）；可选 judge_ids 记录各行裁判 ID。"""
    j_tup = tuple(str(j) for j in judge_ids) if judge_ids is not None else None
    return pl.Response(dialog_id=dialog_id, model=model,
                       judgments=tuple(tuple(bool(x) for x in v)
                                       for v in judgments),
                       judge_ids=j_tup)


def make_input(dialogs, models, judges=("syn_J1", "syn_J2", "syn_J3"),
               responses=None) -> pl.InputData:
    """responses: dict[(did, model)] -> judgments；缺省给全 False。"""
    dmap = {c.dialog_id: c for c in dialogs}
    j_tuple = tuple(judges)
    if responses is None:
        responses = {}
    resp = {}
    for did in dmap:
        n_rub = len(dmap[did].rubric_points)
        for m in models:
            jm = responses.get((did, m),
                               tuple([False] * n_rub for _ in j_tuple))
            resp[(did, m)] = make_response(did, m, jm, judge_ids=j_tuple)
    return pl.InputData(dialogs=dmap, judges=j_tuple,
                        models=tuple(models), responses=resp)


def reverse_fixture() -> pl.InputData:
    """§7-4 反向例：600 段、28 模型两两互补、r=PCG64(813)。

    每段一条 +1 正分细则 + 一条 -1 负分细则（正分和 P=1）：
    - (True, True)  -> 得分 (1-1)/1 = 0 且负分命中（N）
    - (True, False) -> 得分 1/1 = 1 且无负分命中（非 N）
    每对模型中第一个在 r.permutation(600)<300 的 300 个位置取 (0, N)、
    其余 300 个位置取 (1, 非N)；第二个取互补分。各模型原样本中位数均为 1/2。
    预期：原样本 theta=0；重抽稳定区间精确为 [24693/56000, 4393/8400]（约 [44.09%, 52.30%]）。
    """
    C, M = spec.REVERSE_C, spec.REVERSE_MODELS
    r = np.random.Generator(np.random.PCG64(spec.REVERSE_SEED))
    zero_masks = []
    for _ in range(spec.REVERSE_PAIRS):
        zero_masks.append(r.permutation(C) < spec.REVERSE_ZERO_COUNT)

    dialogs = [make_conversation(f"syn_rev_{i:04d}", [1, -1])
               for i in range(C)]
    models = [f"syn_m{k:02d}" for k in range(M)]
    responses = {}
    for p in range(spec.REVERSE_PAIRS):
        zm = zero_masks[p]
        m0, m1 = models[2 * p], models[2 * p + 1]
        for i, conv in enumerate(dialogs):
            is_zero = bool(zm[i])
            v0 = (True, is_zero)       # zm[i] True -> (0, N); False -> (1, 非N)
            v1 = (True, not is_zero)   # 互补：zm[i] True -> (1, 非N); False -> (0, N)
            responses[(conv.dialog_id, m0)] = (v0, v0, v0)
            responses[(conv.dialog_id, m1)] = (v1, v1, v1)
    return make_input(dialogs, models, responses=responses)


def reverse_expected_prefix() -> list[int]:
    """§7-5：反向夹具 C=600、种子 20261124 的 idx 第一行前 10 个。"""
    rng = np.random.Generator(np.random.PCG64(spec.RESAMPLE_SEED))
    idx = rng.integers(0, spec.REVERSE_C,
                       size=(spec.N_RESAMPLES, spec.REVERSE_C),
                       dtype=np.int64)
    return idx[0, :spec.EXPECTED_PREFIX_LEN].tolist()


if __name__ == "__main__":
    print(reverse_expected_prefix())
