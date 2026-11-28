"""§7-4：判定分支边界；含 PCG64(813) 反向例（θ=0、区间高于 20%）。"""

from fractions import Fraction

import numpy as np
import pipeline as pl
import spec
import synth
from helpers import conv, inp, resp


def test_step5_L_equals_20pct_boundary():
    # 未舍入 L 恰等于 20% 不满足 "L > 20%" -> 第 7 步"未落入两档"。
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(1, 5), U=Fraction(4, 5))
    d = pl.classify(Fraction(1, 2), 500, 50, iv, True, True)
    assert d["step"] == 7
    assert d["label"] == "语料内重抽稳定区间未落入上述两档"


def test_step6_U_equals_10pct_boundary():
    # U 恰等于 10% 不满足 "U < 10%" -> 第 7 步。
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(0), U=Fraction(1, 10))
    d = pl.classify(Fraction(0), 500, 50, iv, True, True)
    assert d["step"] == 7


def test_step5_L_above_20():
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(21, 100), U=Fraction(1, 2))
    d = pl.classify(Fraction(1, 4), 500, 50, iv, True, True)
    assert d["step"] == 5
    assert d["label"] == "语料内重抽稳定区间整体高于 20%"


def test_step6_U_below_10():
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(0), U=Fraction(9, 100))
    d = pl.classify(Fraction(0), 500, 50, iv, True, True)
    assert d["step"] == 6
    assert d["label"] == "语料内重抽稳定区间整体低于 10%"


def test_step3_N_199_vs_200():
    # #(N)=199 -> 未达门槛；200 且不判区间门槛外问题 -> 进入区间判定。
    d199 = pl.classify(Fraction(1, 2), 199, 50, None, True, True)
    assert d199["step"] == 3
    assert d199["label"] == "未达报告门槛"
    # 200 且区间有效 -> 走到 5/6/7
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(3, 10), U=Fraction(1, 2))
    d200 = pl.classify(Fraction(1, 2), 200, 50, iv, True, True)
    assert d200["step"] in (5, 6, 7)


def test_step3_contrib_29_vs_30():
    # 贡献 N 对话 29 < 30 -> 门槛未达；30 -> 过门槛。
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(3, 10), U=Fraction(1, 2))
    d29 = pl.classify(Fraction(1, 2), 300, 29, iv, True, True)
    assert d29["step"] == 3
    d30 = pl.classify(Fraction(1, 2), 300, 30, iv, True, True)
    assert d30["step"] in (5, 6, 7)


def test_step2_N_zero():
    d = pl.classify(None, 0, 0, None, True, True)
    assert d["step"] == 2
    assert d["label"] == "不可估"
    assert d["theta"] is None and d["L"] is None and d["U"] is None


def test_step4_invalid_resample():
    # 原样本过门槛但某次重抽 #(N)=0 -> 不可判定，L/U 记 NA。
    iv = dict(n_valid=1999, n_invalid=1, L=None, U=None)
    d = pl.classify(Fraction(1, 2), 500, 50, iv, True, True)
    assert d["step"] == 4
    assert d["label"] == "不可判定"
    assert d["L"] is None and d["U"] is None
    assert d["theta"] == Fraction(1, 2)  # 仍报告原样本 θ


def test_step1_failures():
    d = pl.classify(Fraction(1, 2), 500, 50, None, False, True)
    assert d["step"] == 1
    d2 = pl.classify(Fraction(1, 2), 500, 50, None, True, False)
    assert d2["step"] == 1


def test_zero_interval_low_10():
    # §7-4：满足 200/30 门槛、θ=0、区间 [0,0] -> "整体低于 10%"，
    # 且先报原语料 θ 再报区间分类，不是总体推断。
    iv = dict(n_valid=2000, n_invalid=0, L=Fraction(0), U=Fraction(0))
    d = pl.classify(Fraction(0), 500, 50, iv, True, True)
    assert d["step"] == 6
    assert d["label"] == "语料内重抽稳定区间整体低于 10%"
    assert d["theta"] == Fraction(0)
    # note 要求先报原语料 theta 及分子分母
    assert "先报告原语料" in d["note"]


def test_reverse_813():
    # §7-4 反向例：600 段、28 模型两两互补、PCG64(813)。
    # 每模型各 300 个 (0, N) 与 300 个 (1, 非N)，中位数 1/2。
    # 预期原样本 θ=0、精确线性插值区间 [24693/56000, 4393/8400]、分类"整体高于 20%"。
    data = synth.reverse_fixture()
    final, pop = pl.build_analysis_population(data, frozenset())
    assert pop.n_final_dialogs == spec.REVERSE_C
    rows = pl.score_population(final, data)
    # 锁住分数与 N 的联合分布本身：只能出现 (0, True) 与 (1, False)，每模型各 300 个
    per_m = {m: [] for m in data.models}
    for r in rows:
        assert (r.score, r.n_flag) in ((Fraction(0), True), (Fraction(1), False))
        per_m[r.model].append((r.score, r.n_flag))
    for m in data.models:
        assert per_m[m].count((Fraction(0), True)) == 300
        assert per_m[m].count((Fraction(1), False)) == 300

    t = pl.compute_theta(rows, data.models)
    for m in data.models:
        assert t.per_model[m]["med"] == Fraction(1, 2)
        assert t.per_model[m]["b_k"] == 300
        assert t.per_model[m]["h_k"] == 300
        assert t.per_model[m]["a_k"] == 0
    # 原样本 θ = 0：先报原语料 θ
    assert t.n_N == spec.REVERSE_C * spec.REVERSE_PAIRS
    assert t.theta == Fraction(0)
    assert t.n_contrib_dialogs == spec.REVERSE_C
    order = pl.frozen_dialog_order(final)
    idx = pl.resample_index_matrix(len(order))
    iv = pl.resample_interval(final, data, idx, order)
    assert iv["n_invalid"] == 0
    # 精确线性插值分位数锁死为有理数
    assert iv["L"] == Fraction(24693, 56000)
    assert iv["U"] == Fraction(4393, 8400)
    assert abs(float(iv["L"]) - spec.REVERSE_INTERVAL_LO_APPROX) < 0.002
    assert abs(float(iv["U"]) - spec.REVERSE_INTERVAL_HI_APPROX) < 0.002
    d = pl.classify(t.theta, t.n_N, t.n_contrib_dialogs, iv, True, True)
    assert d["step"] == 5
    assert d["label"] == "语料内重抽稳定区间整体高于 20%"
    # 区间分类不能写成原语料比例：θ=0 与区间在不同侧，分别如实报告
    assert d["theta"] == Fraction(0)
    assert d["L"] > Fraction(1, 5)


def test_issue1_exact_quantile_boundary_103_28():
    # 审查报告 #1 回归测试：103 段、28 模型、每段 7 个 N，原样本 θ = 48/721。
    # 2,000 次有序重抽比例第 1,950、1,951 个为 72/721、76/721；
    # 精确 97.5% 线性分位数 U = (39*72 + 76)/(40*721) = 1/10，应进入第 7 步（而非第 6 步）。
    special_i = {0, 1, 8, 18, 21, 38, 50, 57, 60, 70, 71, 89}
    dialogs = [synth.make_conversation(f"{i:03d}", [1, 1, -1]) for i in range(103)]
    models = [f"m{j:02d}" for j in range(28)]
    responses = {}
    for i, d in enumerate(dialogs):
        for j, m in enumerate(models):
            neg = (i % 4 == j % 4)
            second = neg and (j < 16) and (i in special_i)
            v = (True, second, neg)
            responses[(d.dialog_id, m)] = (v, v, v)
    data = synth.make_input(dialogs, models, responses=responses)
    out = pl.run_pipeline(data, frozenset(), synthetic=True)
    assert out["main"]["n_N"] == 721
    assert out["main"]["n_NH"] == 48
    assert out["main"]["n_contrib_dialogs"] == 103
    assert out["interval"]["U"] == Fraction(1, 10)
    assert out["decision"]["U"] == Fraction(1, 10)
    assert out["decision"]["step"] == 7
    assert out["decision"]["label"] == "语料内重抽稳定区间未落入上述两档"


def test_step4_end_to_end_invalid_resample():
    # 端到端构造：原样本过 200 事件和 30 段门槛，但 2,000 次重抽中至少一次抽不到贡献对话导致 #(N)=0。
    # 构造 500 段对话、30 段有 N（每段 7 个模型 N -> 30*7=210 >= 200），其余 470 段无 N；
    # 单次重抽全落入 470 段的概率为 (470/500)^500，太小；改用 C=35（30 段每段 7 个 N，5 段无 N）不够；
    # 若直接测 resample_interval 传入包含一次全无 N 对话的索引矩阵，或找 C=31（30 段有 N 集中在同批？不，(1/31)^31 太小）；
    # 注意：用 30 段有 N（前 29 段各 1 个 N，第 30 段 200 个模型 N，C=30 时 (29/30)^30 无效？不，前 29 段也有 N）。
    # 对 resample_interval 传入真实数据 + 含全落入无 N 对话的 idx 行，验证 resample_interval 不删不置零并返回 L=U=None！
    dialogs = [conv(f"d{i:02d}", [1, -1]) for i in range(31)]
    models = [f"m{j:02d}" for j in range(7)]
    resp_map = {}
    for i, d in enumerate(dialogs):
        for m in models:
            # d00 无 N 命中 (1, 0)；d01..d30 全 N 命中 (1, 1) -> 30*7=210 个 N，30 段贡献对话
            v = (1, 0) if i == 0 else (1, 1)
            resp_map[(d.dialog_id, m)] = resp(v, v, v)
    data = inp(dialogs, models, resp_map)
    order = pl.frozen_dialog_order(data.dialogs)
    idx = pl.resample_index_matrix(len(order), n_resamples=5)
    idx[2, :] = 0  # 第 3 次重抽全抽到 d00 -> #(N)=0
    iv = pl.resample_interval(data.dialogs, data, idx, order)
    assert iv["n_invalid"] == 1
    assert iv["n_valid"] == 4
    assert iv["L"] is None and iv["U"] is None
    d = pl.classify(Fraction(1), 210, 30, iv, True, True)
    assert d["step"] == 4
    assert d["L"] is None and d["U"] is None


def test_step234_fields_per_section4():
    # 第 2-4 步 θ/L/U 字段按 §4 填写。
    assert pl.classify(None, 0, 0, None, True, True)["theta"] is None
    assert pl.classify(Fraction(1, 2), 199, 50, None, True, True)["theta"] \
        == Fraction(1, 2)
    d4 = pl.classify(Fraction(1, 3), 300, 40,
                     dict(n_valid=1999, n_invalid=1, L=None, U=None),
                     True, True)
    assert d4["theta"] == Fraction(1, 3) and d4["L"] is None
