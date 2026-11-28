"""§5 Q2 普查口径、分层表与限制语测试（对应审查报告 #7、#8）。"""

from fractions import Fraction

import pipeline as pl
from helpers import conv, inp, resp


def test_q2_uses_full_census_and_marks_pilot():
    # 审查报告 #7：两段合成对话的上界分别为 0（试点）与 0.9（非试点）。
    # Q2 普查应包含全部含负项对话（两段，不因 Q1 剔除试点而漏掉）、中位数 0.45，并标出试点。
    d_pilot = conv("pilot_d", [1, -1], theme="t1", axes=("ax1",))     # U = 1 - 1/1 = 0
    d_nonpilot = conv("nonpilot_d", [10, -1], theme="t2", axes=("ax2",))  # U = 1 - 1/10 = 0.9
    resp_map = {
        (d_pilot.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0)),
        (d_nonpilot.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0)),
    }
    data = inp([d_pilot, d_nonpilot], ["m0"], resp_map)
    out = pl.run_pipeline(data, frozenset([d_pilot.dialog_id]), synthetic=True)
    # Q1 分析总体只保留非试点 1 段
    assert out["population"]["n_final_dialogs"] == 1
    # Q2 普查必须为 2 段、中位数 0.45，且试点标记为 True
    q2 = out["q2"]
    assert q2["summary"]["n"] == 2
    assert q2["summary"]["median"] == 0.45
    by_id = {r["dialog_id"]: r for r in q2["rows"]}
    assert by_id[d_pilot.dialog_id]["pilot"] is True
    assert by_id[d_nonpilot.dialog_id]["pilot"] is False
    assert q2["n_pilot_in_applicable"] == 1


def test_q2_strata_cross_axis_tie_and_limitation():
    # 审查报告 #8：一段 [10, -1, -1] 的两个同权最负项分属 x、y 两轴，
    # 必须在轴分层表的"跨轴并列"中计一次（每段在每张表只计一次），并输出主题、最负点值分层与限制语。
    d_tie = conv("d_tie", [10, -1, -1], theme="emergency", axes=("x", "y"))
    d_single = conv("d_single", [10, -5, -1], theme="general", axes=("x",))
    d_noneg = conv("d_noneg", [5, 5], theme="general")
    dialogs = {d.dialog_id: d for d in (d_tie, d_single, d_noneg)}

    q2 = pl.q2_survey(dialogs, pilot_ids=frozenset([d_tie.dialog_id]), source="main")
    assert q2["n_total_dialogs"] == 3
    assert q2["n_without_negative"] == 1
    assert q2["n_applicable"] == 2
    # 轴表：x 计 1 次，"跨轴并列"计 1 次，总和恰为 2
    assert q2["by_axis"]["跨轴并列"]["n"] == 1
    assert q2["by_axis"]["x"]["n"] == 1
    assert sum(v["n"] for v in q2["by_axis"].values()) == 2
    # 主题表与最负点值表
    assert q2["by_theme"]["emergency"]["n"] == 1
    assert q2["by_theme"]["general"]["n"] == 1
    assert q2["by_most_negative_points"]["-1"]["n"] == 1
    assert q2["by_most_negative_points"]["-5"]["n"] == 1
    # 每次报告必附可达性限制语（PREREG §5）
    assert "忽略细则之间的逻辑关系" in q2["limitation"]
    assert "1,483" in q2["limitation"] or "36/46" in q2["limitation"]


def test_q2_professional_strata_and_axis_unprovided():
    # 审查报告 #7 & #8：独立的主库全集与 Professional 普查输入；
    # Professional 按最负点值与 use_case 分层，轴标为"未提供"。
    d_psych = conv("psych_d", [10, -2], theme="psych", axes=("comm",))
    d_main_extra = conv("main_extra", [10, -8], theme="cardio", axes=("acc", "comp"))
    d_prof1 = conv("prof_1", [10, -5], use_case="diagnosis")
    d_prof2 = conv("prof_2", [10, -2], use_case="triage")
    d_prof_noneg = conv("prof_3", [10], use_case="triage")

    data = inp([d_psych], ["m0"], {(d_psych.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))})
    full_main = {d.dialog_id: d for d in (d_psych, d_main_extra)}
    prof_map = {d.dialog_id: d for d in (d_prof1, d_prof2, d_prof_noneg)}

    out = pl.run_pipeline(
        data,
        frozenset(),
        q2_main_dialogs=full_main,
        q2_professional_dialogs=prof_map,
        synthetic=True,
    )
    assert out["q2"]["summary"]["n"] == 2
    assert out["q2"]["by_axis"]["跨轴并列"]["n"] == 1
    prof = out["q2"]["professional"]
    assert prof is not None
    assert prof["n_total_dialogs"] == 3
    assert prof["n_without_negative"] == 1
    assert prof["summary"]["n"] == 2
    assert prof["by_use_case"]["diagnosis"]["n"] == 1
    assert prof["by_use_case"]["triage"]["n"] == 1
    assert prof["by_most_negative_points"]["-5"]["n"] == 1
    assert prof["by_most_negative_points"]["-2"]["n"] == 1
    assert list(prof["by_axis"].keys()) == ["未提供"]
    assert all(r["axis_stratum"] == "未提供" for r in prof["rows"])
    assert "忽略细则之间的逻辑关系" in prof["limitation"]
