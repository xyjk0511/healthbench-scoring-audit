"""§7-2：中位参照线；奇/偶数；等于 m_k 计入 H；全并列；模型内 NA 不传染。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def test_median_odd_even():
    assert pl.median_fraction([Fraction(1, 2), Fraction(1, 4),
                               Fraction(3, 4)]) == Fraction(1, 2)
    assert pl.median_fraction([Fraction(0), Fraction(1, 2), Fraction(1, 2),
                               Fraction(1)]) == Fraction(1, 2)
    assert pl.median_fraction([Fraction(1, 3), Fraction(2, 3)]) == \
        Fraction(1, 2)


def _one_dialog_all_same(n_models, n_flag_val=True):
    """1 段对话（含一条 -1 负分细则），n_models 个模型，
    所有回答判定相同 -> 全并列。"""
    d = conv("d0", [1, -1])
    # 每回答三裁判都判 (1,1) -> 合并 (1,1)：命中 +1 与 -1 -> s=0，N
    rows = [(1, 1)] * 3
    resp_map = {(d.dialog_id, m): resp((1, 1), (1, 1), (1, 1))
                for m in [f"m{i}" for i in range(n_models)]}
    return inp([d], [f"m{i}" for i in range(n_models)], resp_map)


def test_all_tied_theta_theta0_bound_one():
    # §7-2：每个模型内部全部分数并列且总 N>0 时 θ、θ0、机械下界均为 1。
    data = _one_dialog_all_same(4)
    final = {data.dialogs["syn_d0"].dialog_id: data.dialogs["syn_d0"]}
    rows = pl.score_population(final, data)
    t = pl.compute_theta(rows, data.models)
    assert t.n_N == 4
    assert t.theta == Fraction(1)
    assert t.theta0 == Fraction(1)
    assert t.mech_lower == Fraction(1)
    assert t.n_tied_at_median == 4


def test_all_tied_B0_all_na():
    # §7-2：总 N=0 时 θ、θ0、机械下界均 NA。
    d = conv("d0", [1, 2])           # 无负分细则
    # 但无负分细则的对话会被分析总体筛掉；直接构造只含正分的行来测 B=0。
    rows = [pl.ScoreRow("d0", "m0", Fraction(1), False),
            pl.ScoreRow("d0", "m1", Fraction(1), False)]
    t = pl.compute_theta(rows, ("m0", "m1"))
    assert t.n_N == 0
    assert t.theta is None
    assert t.theta0 is None
    assert t.mech_lower is None
    assert t.per_model["m0"]["weight"] is None


def test_equal_to_median_counts_H():
    # 分数恰等于 m_k 计入 H（§0/§3.4）。
    # 单模型 3 回答：分数 0, 1, 1 -> 中位 1；s>=1 的两回答计入 H。
    d = conv("d0", [1])
    rows = [pl.ScoreRow("d0", "m0", Fraction(0), False),
            pl.ScoreRow("d0", "m0", Fraction(1), False),
            pl.ScoreRow("d0", "m0", Fraction(1), False)]
    t = pl.compute_theta(rows, ("m0",))
    assert t.per_model["m0"]["med"] == Fraction(1)
    assert t.per_model["m0"]["h_k"] == 2
    assert t.n_H == 2


def test_partial_model_NA_not_propagated():
    # §7-2/§3.5：部分模型没有 N、总 N>0 时，NA 不传入合并 θ。
    # m0 有 2 个 N 回答（都 H），m1 无 N。
    rows = [
        pl.ScoreRow("d0", "m0", Fraction(1), True),
        pl.ScoreRow("d0", "m0", Fraction(1), True),
        pl.ScoreRow("d0", "m1", Fraction(1), False),
        pl.ScoreRow("d0", "m1", Fraction(0), False),
    ]
    t = pl.compute_theta(rows, ("m0", "m1"))
    # m0: s 全 1 -> med=1, h_k=2, b_k=2, a_k=2 -> theta_k=1
    # m1: s {1,0} med=1/2, h_k=1, b_k=0 -> theta_k=NA, weight=0
    assert t.per_model["m1"]["theta_k"] is None
    assert t.per_model["m1"]["weight"] == Fraction(0)
    assert t.theta == Fraction(2, 2)  # 合并 θ=1，不含 m1 的 NA
    assert t.theta == Fraction(1)
