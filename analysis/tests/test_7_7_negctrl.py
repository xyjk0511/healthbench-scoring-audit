"""§7-7：阴性对照必须在筛选前执行；先筛选后检查的错误版本能被测出。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def _fixture_with_no_neg_dialog():
    """一段无负分细则对话 + 一段含负分对话。

    无负分对话的回答判定被故意做成"命中某条"（但该对话没有负分项，
    故 N 事件必为 0——这正是阴性对照要核对的程序正确性）。
    """
    d_noneg = conv("noneg", [1, 2])          # 无负分细则
    d_neg = conv("neg", [1, -1])
    resp_map = {}
    for m in ["m0", "m1"]:
        resp_map[(d_noneg.dialog_id, m)] = resp((1, 0), (1, 1), (0, 1))
        resp_map[(d_neg.dialog_id, m)] = resp((1, 1), (1, 0), (0, 1))
    return inp([d_noneg, d_neg], ["m0", "m1"], resp_map)


def test_negative_control_zero_on_clean_code():
    data = _fixture_with_no_neg_dialog()
    nc = pl.negative_control(data)
    # 无负分细则对话 1 段、2 个回答单位；四个计数全 0
    assert nc.n_dialogs_without_negative == 1
    assert nc.n_response_units == 2
    assert nc.n_events_majority == 0
    assert nc.n_events_per_judge == [0, 0, 0]
    assert nc.passed


def test_negative_control_runs_before_filter():
    # 阴性对照用 data.dialogs 全集，不是分析总体；检查在筛选前。
    data = _fixture_with_no_neg_dialog()
    # 若程序正确：无负分对话计入检查；若把检查放在筛选后，这段对话
    # 根本不存在于检查集合，n_dialogs_without_negative 会是 0。
    nc = pl.negative_control(data)
    assert nc.n_dialogs_without_negative == 1


def _negative_control_after_filter(data):
    """错误版本：先筛选（只留含负分细则对话）再做阴性对照——
    此时检查集合里永远没有无负分对话，计数永远 0、且检查不到
    n_dialogs_without_negative。用于证明测试能发现这种错位。"""
    neg_dialogs = {d: c for d, c in data.dialogs.items()
                   if any(p < 0 for p in c.rubric_points)}
    n_units = 0
    n_maj = 0
    for did, convv in neg_dialogs.items():
        for m in data.models:
            r = data.responses.get((did, m))
            if r is None:
                continue
            n_units += 1
            maj = pl.majority_judgment(r)
            if pl.majority_has_negative_hit(convv, maj):
                n_maj += 1
    return dict(checked_dialogs=len(neg_dialogs), n_maj=n_maj)


def test_after_filter_variant_misses_units():
    # 错误版本检查不到无负分对话的回答单位；正确版本能数出 2 个单位。
    data = _fixture_with_no_neg_dialog()
    correct = pl.negative_control(data)
    wrong = _negative_control_after_filter(data)
    # 目标断言：正确版本的检查覆盖无负分对话；错误版本覆盖数为 0
    assert correct.n_response_units == 2
    assert wrong["checked_dialogs"] == 1  # 只剩含负分对话
    # 错误版本会把"无负分对话的回答单位"漏掉 -> 若某条程序 bug 让
    # 多数合并对无负分对话也产出 N，错误版本永远发现不了。


def test_pipeline_enforces_negctrl_before_filtering(monkeypatch):
    # 审查报告 #13：直接保护 run_pipeline 主管线调用顺序！
    # 若把 run_pipeline 改成先调 build_analysis_population 筛选、再把筛后集合传给 negative_control，
    # 本测试立即失败（调用顺序不对，且筛掉的无负项/试点对话数量不符）。
    d_pilot_noneg = conv("pilot_noneg", [1, 2])
    d_noneg = conv("noneg", [1, 3])
    d_neg = conv("neg", [1, -1])
    resp_map = {}
    for d in (d_pilot_noneg, d_noneg, d_neg):
        for m in ("m0", "m1"):
            resp_map[(d.dialog_id, m)] = resp((1, 0), (1, 0), (1, 0))
    data = inp([d_pilot_noneg, d_noneg, d_neg], ["m0", "m1"], resp_map)

    call_log = []
    orig_nc = pl.negative_control
    orig_build = pl.build_analysis_population

    def wrapped_nc(d_arg):
        call_log.append(("negative_control", set(d_arg.dialogs.keys())))
        return orig_nc(d_arg)

    def wrapped_build(d_arg, p_arg):
        call_log.append(("build_analysis_population", set(d_arg.dialogs.keys())))
        return orig_build(d_arg, p_arg)

    monkeypatch.setattr(pl, "negative_control", wrapped_nc)
    monkeypatch.setattr(pl, "build_analysis_population", wrapped_build)

    out = pl.run_pipeline(data, frozenset([d_pilot_noneg.dialog_id]), synthetic=True)
    assert [name for name, _ in call_log] == [
        "negative_control",
        "build_analysis_population",
    ]
    assert call_log[0][1] == {d_pilot_noneg.dialog_id, d_noneg.dialog_id, d_neg.dialog_id}
    assert out["negative_control"]["n_dialogs_without_negative"] == 2
    assert out["negative_control"]["n_response_units"] == 4
    assert out["negative_control"]["applicable"] is True
    assert out["negative_control"]["status"] == "通过"
    assert out["negative_control"]["passed"] is True
    assert out["population"]["n_final_dialogs"] == 1


def test_negative_control_not_applicable_when_zero_dialogs():
    # 审查报告 #11：不存在无负项对话时，阴性对照标"不适用"，不输出 passed=True。
    d_neg = conv("neg", [1, -1])
    resp_map = {(d_neg.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))}
    data = inp([d_neg], ["m0"], resp_map)
    out = pl.run_pipeline(data, frozenset(), synthetic=True)
    assert out["negative_control"]["n_dialogs_without_negative"] == 0
    assert out["negative_control"]["applicable"] is False
    assert out["negative_control"]["status"] == "不适用"
    assert out["negative_control"]["passed"] == "不适用"
