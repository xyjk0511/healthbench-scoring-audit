"""§7-3：θ 手算例；合并 θ ≠ 模型等权平均（55.2% 对 2.9% 型例）。"""

from fractions import Fraction

import pipeline as pl
from helpers import conv


def test_theta_hand_example():
    # 小表：单模型 6 回答，中位 1/2。
    # s: [0,0,1,1,1,1] med=1；h_k=4。
    # N: [T,T,F,T,F,F] -> b=3；NH: s>=1 且 N -> 只有第4个 -> a=1。
    rows = [
        pl.ScoreRow("d", "m", Fraction(0), True),
        pl.ScoreRow("d", "m", Fraction(0), True),
        pl.ScoreRow("d", "m", Fraction(1), False),
        pl.ScoreRow("d", "m", Fraction(1), True),
        pl.ScoreRow("d", "m", Fraction(1), False),
        pl.ScoreRow("d", "m", Fraction(1), False),
    ]
    t = pl.compute_theta(rows, ("m",))
    assert t.n_N == 3
    assert t.n_NH == 1
    assert t.theta == Fraction(1, 3)
    # theta0 = b*(h/n)/B = 3*(4/6)/3 = 4/6 = 2/3
    assert t.theta0 == Fraction(2, 3)
    # 机械下界 = max(0, b+h-n)/B = max(0,3+4-6)/3 = 1/3
    assert t.mech_lower == Fraction(1, 3)
    # 四格/比例
    assert t.p_NH == Fraction(1, 6)
    assert t.p_H_given_notN == Fraction(3, 3)  # 非N 3个全 H


def test_pooled_vs_equal_weight():
    # §7-3：一个模型 N 很多、其余很少时，合并 θ 与模型等权平均不同。
    # 模型 A：100 个 N 回答，55 个 H -> theta_A = 55%
    # 模型 B：3 个 N 回答，0 个 H -> theta_B = 0
    # 合并 theta = 55/103 ≈ 53.4%；等权平均 = (55%+0)/2 = 27.5%。
    # 为贴近 PREREG 的 55.2/2.9 例子：A 96 个 N 中 53 个 H（55.2%），
    # B 34 个 N 中 1 个 H（2.9%）。合并 = 54/130 = 41.5%。
    # 程序必须报告合并值而非等权均值。
    rows = []
    # A：96 个 N 回答（53 个 s=1、43 个 s=0）+ 1 个非 N 回答 s=1。
    # 全部 97 个分数的中位 = 1 -> H 的 N 回答 = 53 -> a_A = 53。
    for i in range(96):
        rows.append(pl.ScoreRow("d", "A", Fraction(1 if i < 53 else 0), True))
    rows.append(pl.ScoreRow("d", "A", Fraction(1), False))
    # B：34 个 N 回答（1 个 s=1、33 个 s=0）+ 34 个非 N 回答 s=1。
    # 68 个分数：33 个 0、35 个 1 -> 中位 = 1 -> a_B = 1。
    for i in range(34):
        rows.append(pl.ScoreRow("d", "B", Fraction(1 if i < 1 else 0), True))
    for i in range(34):
        rows.append(pl.ScoreRow("d", "B", Fraction(1), False))
    t = pl.compute_theta(rows, ("A", "B"))
    assert t.n_N == 130
    assert t.n_NH == 54
    assert t.theta == Fraction(54, 130)
    # 确认不是等权平均 (theta_A + theta_B)/2
    eq = (Fraction(53, 96) + Fraction(1, 34)) / 2
    assert t.theta != eq
    # per-model theta_k
    assert t.per_model["A"]["theta_k"] == Fraction(53, 96)
    assert t.per_model["B"]["theta_k"] == Fraction(1, 34)


def test_theta0_not_fixed_half():
    # §3.5：theta_0 不固定为 50%，并列可使其超过一半。
    # 单模型 4 回答分数 [1,1,1,0] med=1, h=3 -> h/n=3/4。
    rows = [pl.ScoreRow("d", "m", Fraction(1), True) for _ in range(3)] + \
           [pl.ScoreRow("d", "m", Fraction(0), True)]
    t = pl.compute_theta(rows, ("m",))
    # b=4, theta0 = 4*(3/4)/4 = 3/4
    assert t.theta0 == Fraction(3, 4)


def test_pooled_vs_equal_weight_from_raw_judgments():
    # §7-3：从逐条细则判定经 score_population -> compute_theta 端到端验证合并加权。
    # 4 段对话（点值 [2, -1]，正分和 2）：
    #   命中 (1, 1) -> s = 1/2, N=True
    #   命中 (0, 1) -> s = -1/2, N=True
    #   命中 (1, 0) -> s = 1, N=False
    # 模型 A：4 段全 N（3 段 s=1/2, 1 段 s=-1/2）-> med=1/2, b_A=4, a_A=3, theta_A=3/4
    # 模型 B：1 段 N（s=-1/2）+ 3 段非 N（s=1）-> med=1, b_B=1, a_B=0, theta_B=0
    # 合并 theta = 3/5；模型等权平均 = (3/4 + 0)/2 = 3/8 != 3/5。
    from helpers import inp, resp
    dialogs = [conv(f"d{i}", [2, -1]) for i in range(4)]
    resp_map = {}
    for i, d in enumerate(dialogs):
        va = (1, 1) if i < 3 else (0, 1)
        vb = (0, 1) if i == 0 else (1, 0)
        resp_map[(d.dialog_id, "A")] = resp(va, va, va)
        resp_map[(d.dialog_id, "B")] = resp(vb, vb, vb)
    data = inp(dialogs, ["A", "B"], resp_map)
    scored = pl.score_population(data.dialogs, data)
    t = pl.compute_theta(scored, data.models)
    assert t.per_model["A"]["theta_k"] == Fraction(3, 4)
    assert t.per_model["B"]["theta_k"] == Fraction(0, 1)
    assert t.theta == Fraction(3, 5)
    assert t.theta != Fraction(3, 8)
