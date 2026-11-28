"""§7-5：整群重抽；指定索引 [A,A,B] 手算、种子复现、索引前缀一致。"""

from fractions import Fraction

import numpy as np
import pipeline as pl
import spec
import synth
from helpers import conv, inp, resp


def _two_dialog_fixture():
    """两段对话 A、B，各 2 个模型，各 1 正 1 负细则。"""
    a = conv("A", [1, -1])
    b = conv("B", [1, -1])
    # 判定：A 的回答全 N 高分；B 的回答全非 N 低分（示意）。
    resp_map = {
        (a.dialog_id, "m0"): resp((1, 1), (1, 1), (1, 1)),
        (a.dialog_id, "m1"): resp((1, 1), (1, 1), (1, 1)),
        (b.dialog_id, "m0"): resp((0, 0), (0, 0), (0, 0)),
        (b.dialog_id, "m1"): resp((0, 0), (0, 0), (0, 0)),
    }
    return inp([a, b], ["m0", "m1"], resp_map)


def test_cluster_resample_weights_A_twice():
    # 指定索引 [A, A, B]：对话 A 的全部模型回答按两份权重进入，且可与等权 [A, B] 严格区分。
    # 构造：点值 [2, -1]（正分和 2）。
    #   A 回答命中 (1, 1) -> s = 1/2, N=True
    #   B 回答命中 (0, 1) -> s = -1/2, N=True
    # 若不加倍（等权 [A, B]）：各模型分数 [1/2, -1/2]，中位 0 -> A 为 NH、B 非 H -> theta = 1/2。
    # 按 [A, A, B] 加倍 A 权重：各模型分数 [1/2, 1/2, -1/2]，中位 1/2 ->
    #   两份 A 均满足 s >= 1/2（NH=2/模型，共 4），一份 B 不满足（N 共 3/模型，共 6）-> theta = 4/6 = 2/3 != 1/2！
    a = conv("A", [2, -1])
    b = conv("B", [2, -1])
    resp_map = {
        (a.dialog_id, "m0"): resp((1, 1), (1, 1), (1, 1)),
        (a.dialog_id, "m1"): resp((1, 1), (1, 1), (1, 1)),
        (b.dialog_id, "m0"): resp((0, 1), (0, 1), (0, 1)),
        (b.dialog_id, "m1"): resp((0, 1), (0, 1), (0, 1)),
    }
    data = inp([a, b], ["m0", "m1"], resp_map)
    final = data.dialogs
    order = pl.frozen_dialog_order(final)   # ["syn_A", "syn_B"]
    assert order == ["syn_A", "syn_B"]
    pre = pl._precompute_rows(final, data, order, "majority", None)
    t_equal = pl._theta_from_counts(pre, np.array([0, 1], dtype=np.int64), data.models)
    t_double_a = pl._theta_from_counts(pre, np.array([0, 0, 1], dtype=np.int64), data.models)
    assert t_equal == Fraction(1, 2)
    assert t_double_a == Fraction(2, 3)


def test_cluster_resample_median_changes():
    # 重抽改变对话构成后，各模型中位线随之改变。
    # 点值 [1, -1]：
    # A: m0 判定 (0,1) -> 分数 -1(N), m1 判定 (1,0) -> 分数 1(非N)。
    # B: m0 判定 (0,0) -> 分数 0(非N), m1 判定 (1,1) -> 分数 0(N)。
    a = conv("A", [1, -1])
    b = conv("B", [1, -1])
    resp_map = {
        (a.dialog_id, "m0"): resp((0, 1), (0, 1), (0, 1)),  # s=-1, N
        (a.dialog_id, "m1"): resp((1, 0), (1, 0), (1, 0)),  # s=1, 非N
        (b.dialog_id, "m0"): resp((0, 0), (0, 0), (0, 0)),  # s=0, 非N
        (b.dialog_id, "m1"): resp((1, 1), (1, 1), (1, 1)),  # s=0, N
    }
    data = inp([a, b], ["m0", "m1"], resp_map)
    final = data.dialogs
    order = pl.frozen_dialog_order(final)
    pre = pl._precompute_rows(final, data, order, "majority", None)
    # 全样本 [A,B]：m0 分数 [-1, 0] med=-1/2（A 不 H）；m1 分数 [1, 0] med=1/2（B 不 H）-> 原样本 theta=0
    # 重抽 [A,A,B]：m0 分数 [-1, -1, 0] med=-1；m1 分数 [1, 1, 0] med=1
    idx_row = np.array([0, 0, 1], dtype=np.int64)
    t = pl._theta_from_counts(pre, idx_row, data.models)
    # m0 N 回答：A(-1, N) 计两份、都 >= -1 -> NH 2；B(0) 非N
    # m1 N 回答：B(0, N) 一份，med=1 -> 0 < 1 不 H -> NH 0
    # n_N = 2 + 1 = 3, n_NH = 2 -> theta = 2/3
    assert t == Fraction(2, 3)


def test_seed_reproducible_bitwise():
    # 固定种子两次运行逐位相同。
    i1 = pl.resample_index_matrix(50)
    i2 = pl.resample_index_matrix(50)
    assert np.array_equal(i1, i2)
    assert i1.shape == (spec.N_RESAMPLES, 50)
    assert i1.dtype == np.int64


def test_expected_prefix_matches():
    # §7-5：前若干个索引与封存预期索引前缀一致（反向夹具 C=600）。
    idx = pl.resample_index_matrix(spec.REVERSE_C)
    got = idx[0, :spec.EXPECTED_PREFIX_LEN].tolist()
    assert got == spec.EXPECTED_PREFIX_C600
    assert got == [130, 576, 85, 577, 321, 75, 382, 206, 397, 344]
