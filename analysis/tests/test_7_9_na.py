"""§7-9：零分母输出 NA：无 N 模型、全回答皆 N、点值档无事件。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def test_model_without_N_theta_NA():
    rows = [pl.ScoreRow("d", "m0", Fraction(1), False),
            pl.ScoreRow("d", "m0", Fraction(0), True)]
    t = pl.compute_theta(rows, ("m0", "m1"))
    # m1 不在 rows 里（视为无回答）；m0 theta_k 正常
    assert t.per_model["m0"]["theta_k"] == Fraction(0)
    # 单独构造 m1 无 N 的回答
    rows2 = [pl.ScoreRow("d", "m0", Fraction(1), True),
             pl.ScoreRow("d", "m1", Fraction(1), False)]
    t2 = pl.compute_theta(rows2, ("m0", "m1"))
    assert t2.per_model["m1"]["theta_k"] is None  # b_k=0 -> NA
    assert t2.per_model["m1"]["weight"] == Fraction(0)


def test_all_responses_N_pH_notN_NA():
    # 全部回答都是 N -> P(H | 非 N) 无定义 -> NA，不填 0。
    rows = [pl.ScoreRow("d", "m", Fraction(1), True) for _ in range(4)]
    t = pl.compute_theta(rows, ("m",))
    assert t.p_H_given_notN is None
    assert t.n_N == 4


def test_point_bin_empty_NA():
    # §7-9 & 审查报告 #11/第二节：某点值档没有事件 -> 不仅 n_N=0，比例也输出 NA 及原因"NA：无符合条件的回答"。
    # 只命中 -3（属 -4..-1 档）：-10..-8 与 -7..-5 档无事件。
    d = conv("d0", [1, -3])
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 1), (1, 1))}
    data = inp([d], ["m0"], resp_map)
    rows = pl.score_population(data.dialogs, data)
    t = pl.compute_theta(rows, data.models)
    assert t.point_bins["-10..-8"]["n_N"] == 0
    assert t.point_bins["-10..-8"]["prop"] is None
    assert t.point_bins["-10..-8"]["na_reason"] == "NA：无符合条件的回答"
    assert t.point_bins["-7..-5"]["n_N"] == 0
    assert t.point_bins["-7..-5"]["prop"] is None
    assert t.point_bins["-7..-5"]["na_reason"] == "NA：无符合条件的回答"
    assert t.point_bins["-4..-1"]["n_N"] == 1
    assert t.point_bins["-4..-1"]["prop"] == Fraction(1, 1)
    assert t.point_bins["-4..-1"]["na_reason"] is None


def test_theta_NA_when_B0():
    # 审查报告 #10：一段、一模型、一个非 N 回答（恰等于本模型中位数）时，
    # θ、θ0、机械下界为 NA，但有定义的 P(N且H)=0/1=0 与 P(H|非N)=1/1=1 必须保留！
    rows = [pl.ScoreRow("d", "m", Fraction(1), False)]
    t = pl.compute_theta(rows, ("m",))
    assert t.theta is None and t.theta0 is None and t.mech_lower is None
    assert t.p_NH == Fraction(0, 1)
    assert t.p_H_given_notN == Fraction(1, 1)
    from pipeline import _theta_dict
    td = _theta_dict(t)
    assert td["theta"] is None and td["theta0"] is None
    assert td["mech_lower"] is None
    assert td["p_NH"] == 0.0
    assert td["p_H_given_notN"] == 1.0


def test_per_model_four_cells_and_flow_unit_counts():
    # 审查报告 #11：
    # 1) "2 段来源、排除 1 段试点、1 个模型" -> 输出每步对话数与回答单位数（来源 2、排除 1、最终 1）；
    # 2) 每模型输出 N 与 H 的四格计数（N_and_H, N_and_notH, notN_and_H, notN_and_notH）。
    d0 = conv("d0", [1, -1])
    d1 = conv("d1", [1, -1])
    resp_map = {
        (d0.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0)),
        (d1.dialog_id, "m0"): resp((1, 1), (1, 1), (1, 1)),
    }
    data = inp([d0, d1], ["m0"], resp_map)
    out = pl.run_pipeline(data, frozenset([d0.dialog_id]), synthetic=True)
    pop = out["population"]
    assert pop["n_total_dialogs"] == 2
    assert pop["n_total_response_units"] == 2
    assert pop["n_pilot_excluded"] == 1
    assert pop["n_pilot_excluded_response_units"] == 1
    assert pop["n_final_dialogs"] == 1
    assert pop["n_final_response_units"] == 1
    pm = out["main"]["per_model"]["m0"]
    assert pm["N_and_H"] == 1
    assert pm["N_and_notH"] == 0
    assert pm["notN_and_H"] == 0
    assert pm["notN_and_notH"] == 0


def test_empty_population_still_reports_zero_counts():
    # 审查报告 #11：最终总体为空时，仍照常报告零计数，不直接跳过 main。
    d0 = conv("d0", [1, -1])
    resp_map = {(d0.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))}
    data = inp([d0], ["m0"], resp_map)
    out = pl.run_pipeline(data, frozenset([d0.dialog_id]), synthetic=True)
    assert out["status"] == "empty_population"
    assert out["decision"]["step"] == 2
    assert "main" in out
    assert out["main"]["n_responses"] == 0
    assert out["main"]["n_N"] == 0
    assert out["main"]["n_NH"] == 0
    assert out["main"]["n_H"] == 0
    assert out["main"]["p_NH"] is None
    assert out["main"]["per_model"]["m0"]["n_k"] == 0
