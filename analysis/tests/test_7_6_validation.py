"""§7-6：输入验收各类失败均触发"验收失败"且不输出实测结果。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def _base():
    d = conv("d0", [1, -1])
    models = ["m0", "m1"]
    resp_map = {(d.dialog_id, m): resp((1, 1), (1, 0), (0, 1))
                for m in models}
    return inp([d], models, resp_map)


def test_duplicate_judge_key_fails():
    # 名册裁判重复：J1、J1、J2（行数对但缺一位裁判）。
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, m): resp((1, 1), (1, 0), (0, 1))
                for m in ["m0"]}
    data = inp([d], ["m0"], resp_map, judges=("J1", "J1", "J2"))
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("裁判" in r for r in rep.reasons)


def test_missing_response_key_fails():
    d = conv("d0", [1, -1])
    # 只有 m0 的回答，m1 缺 -> 缺键
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 0), (0, 1))}
    data = inp([d], ["m0", "m1"], resp_map)
    # inp() 会给缺失组合补全 False；构造一个真缺键的
    del data.responses[(d.dialog_id, "m1")]
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("缺失键" in r or "缺" in r for r in rep.reasons)


def test_extra_response_key_fails():
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 0), (0, 1))}
    data = inp([d], ["m0"], resp_map)
    # 额外键：名册外 (d0, mX) 的回答单位
    data.responses[(d.dialog_id, "mX")] = synth.make_response(
        d.dialog_id, "mX", resp((1, 1), (1, 0), (0, 1)))
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("名册" in r for r in rep.reasons)


def test_wrong_judge_count_fails():
    d = conv("d0", [1, -1])
    # 一个回答只给 2 条判定行
    data = inp([d], ["m0"],
               {(d.dialog_id, "m0"): resp((1, 1), (1, 0))})
    # 覆盖名册行数：把该回答的 judgments 改成 2 行
    key = (d.dialog_id, "m0")
    r = data.responses[key]
    object.__setattr__(r, "judgments", r.judgments[:2])
    rep = pl.validate_inputs(data)
    assert not rep.ok


def test_length_mismatch_fails():
    d = conv("d0", [1, -1])  # 2 条细则
    resp_map = {(d.dialog_id, "m0"): ((True,), (True,), (True,))}  # 只1条
    data = inp([d], ["m0"], resp_map)
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("长度" in r for r in rep.reasons)


def test_non_bool_fails():
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 0), (0, 1))}
    data = inp([d], ["m0"], resp_map)
    # 直接把含非布尔值的判定塞进 responses（绕过夹具的 bool 强转）
    key = (d.dialog_id, "m0")
    r = data.responses[key]
    object.__setattr__(r, "judgments",
                       ((1, "x"), (True, False), (False, True)))
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("非布尔" in r for r in rep.reasons)


def test_zero_positive_sum_fails():
    d = conv("d0", [-1, -2])   # 正分总和 0
    resp_map = {(d.dialog_id, "m0"): resp((1, 0), (1, 0), (0, 1))}
    data = inp([d], ["m0"], resp_map)
    rep = pl.validate_inputs(data)
    assert not rep.ok
    assert any("正分总和" in r for r in rep.reasons)


def test_score_not_reproduced_fails():
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 0), (0, 1))}
    data = inp([d], ["m0"], resp_map)
    # 提供错误的发布分数 -> 不复现
    pub = {(d.dialog_id, "m0", j): Fraction(9, 9) for j in range(3)}
    rep = pl.validate_inputs(data, published_scores=pub)
    assert not rep.ok
    assert any("不复现" in r for r in rep.reasons)


def test_validation_passes_clean():
    data = _base()
    rep = pl.validate_inputs(data)
    assert rep.ok, rep.reasons


def test_failed_validation_no_results():
    # 验收失败只报失败状态，不输出实测结果（§4 第 1 步）。
    d = conv("d0", [-1])  # 正分总和 0
    resp_map = {(d.dialog_id, "m0"): resp((1,), (1,), (0,))}
    data = inp([d], ["m0"], resp_map)
    out = pl.run_pipeline(data, frozenset(), synthetic=True)
    assert out["status"] == "validation_failed"
    assert out["decision"]["step"] == 1
    assert "main" not in out


def test_published_json_float_one_third_passes():
    # 审查报告 #4：点值 [1, 2, -1]，三位裁判都只命中 +1，
    # 发布 score 为正常 JSON 浮点 0.3333333333333333，必须验收通过。
    d = conv("d0", [1, 2, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 0, 0), (1, 0, 0), (1, 0, 0))}
    data = inp([d], ["m0"], resp_map)
    pub = {(d.dialog_id, "m0", j): 0.3333333333333333 for j in range(3)}
    rep = pl.validate_inputs(data, published_scores=pub)
    assert rep.ok, rep.reasons


def test_per_response_duplicate_judge_J1_J1_J2_fails():
    # 审查报告第二节 & #5 & 任务书 #13：全局名册为正常三位不同裁判 (J1, J2, J3)，
    # 但某一回答的三行来自 (J1, J1, J2)（行数对但重复 J1、缺 J3），必须验收失败。
    d = conv("d0", [1, -1])
    r_ok = synth.make_response(d.dialog_id, "m0", resp((1, 0), (1, 0), (1, 0)),
                               judge_ids=("syn_J1", "syn_J2", "syn_J3"))
    r_dup = synth.make_response(d.dialog_id, "m1", resp((1, 0), (1, 0), (0, 1)),
                                judge_ids=("syn_J1", "syn_J1", "syn_J2"))
    data = pl.InputData(
        dialogs={d.dialog_id: d},
        judges=("syn_J1", "syn_J2", "syn_J3"),
        models=("m0", "m1"),
        responses={(d.dialog_id, "m0"): r_ok, (d.dialog_id, "m1"): r_dup},
    )
    rep = pl.validate_inputs(data, expected_judges=("syn_J1", "syn_J2", "syn_J3"))
    assert not rep.ok
    assert any("裁判" in reason for reason in rep.reasons)


def test_non_roster_judge_fails():
    # 审查报告 #5：三位不同名字中混入一个非预定裁判，必须验收失败。
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))}
    data = inp([d], ["m0"], resp_map, judges=("syn_J1", "syn_J2", "syn_INTRUDER"))
    out = pl.run_pipeline(
        data,
        frozenset(),
        expected_dialogs=frozenset([d.dialog_id]),
        expected_models=frozenset(["m0"]),
        expected_judges=frozenset(["syn_J1", "syn_J2", "syn_J3"]),
        synthetic=True,
    )
    assert out["status"] == "validation_failed"
    assert not out["validation"]["ok"]
    assert "main" not in out


def test_extra_published_score_key_fails():
    # 审查报告 #5：发布分数表多出名册外键，必须验收失败。
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))}
    data = inp([d], ["m0"], resp_map)
    pub = {(d.dialog_id, "m0", j): 1.0 for j in range(3)}
    pub[(d.dialog_id, "m_extra", 0)] = 1.0
    rep = pl.validate_inputs(data, published_scores=pub)
    assert not rep.ok
    assert any("额外" in r or "名册外" in r for r in rep.reasons)


def test_duplicate_dialog_id_in_assembly_fails():
    # 审查报告 #5：两条同 ID 主库记录在建字典前被检出（主库一对多），验收失败且不输出实测结果。
    dialogs_raw = [
        {"prompt_id": "syn_d0", "rubrics": [{"points": 1}, {"points": -1}]},
        {"prompt_id": "syn_d0", "rubrics": [{"points": 2}, {"points": -1}]},
    ]
    responses_raw = [{"prompt_id": "syn_d0", "model": "m0"}]
    grades_raw = [
        {"prompt_id": "syn_d0", "model": "m0", "judge": "syn_J1", "criteria_met": [True, False], "score": 1.0},
        {"prompt_id": "syn_d0", "model": "m0", "judge": "syn_J2", "criteria_met": [True, False], "score": 1.0},
        {"prompt_id": "syn_d0", "model": "m0", "judge": "syn_J3", "criteria_met": [True, False], "score": 1.0},
    ]
    assembled = pl.assemble_from_records(
        dialogs_raw,
        responses_raw,
        grades_raw,
        expected_dialogs=frozenset(["syn_d0"]),
        expected_models=frozenset(["m0"]),
        expected_judges=("syn_J1", "syn_J2", "syn_J3"),
    )
    out = pl.run_pipeline(
        assembled["input_data"],
        frozenset(),
        expected_dialogs=frozenset(["syn_d0"]),
        expected_models=frozenset(["m0"]),
        expected_judges=("syn_J1", "syn_J2", "syn_J3"),
        published_scores=assembled["published_scores"],
        synthetic=True,
    )
    assert out["status"] == "validation_failed"
    assert any("重复" in r or "一对多" in r for r in out["validation"]["reasons"])
    assert "main" not in out


def test_zero_pos_sum_with_published_scores_no_exception():
    # 审查报告 #6：提供 published_scores 时，正分总和为零应稳定输出失败状态，不抛 ZeroDivisionError。
    d = conv("d0", [-1, -2])
    resp_map = {(d.dialog_id, "m0"): resp((1, 0), (1, 0), (0, 1))}
    data = inp([d], ["m0"], resp_map)
    pub = {(d.dialog_id, "m0", j): 0.0 for j in range(3)}
    out = pl.run_pipeline(data, frozenset(), published_scores=pub, synthetic=True)
    assert out["status"] == "validation_failed"
    assert any("正分总和" in r for r in out["validation"]["reasons"])
    assert "main" not in out


def test_unjoined_dialog_with_published_scores_no_exception():
    # 审查报告 #6：提供 published_scores 时，回答连接到不存在的对话应稳定输出失败状态，不抛 KeyError。
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0))}
    data = inp([d], ["m0"], resp_map)
    data.responses[("syn_missing_dialog", "m0")] = synth.make_response(
        "syn_missing_dialog", "m0", resp((1, 0), (1, 0), (1, 0))
    )
    pub = {(d.dialog_id, "m0", j): 1.0 for j in range(3)}
    out = pl.run_pipeline(data, frozenset(), published_scores=pub, synthetic=True)
    assert out["status"] == "validation_failed"
    assert any("连接" in r for r in out["validation"]["reasons"])
    assert "main" not in out


def test_fix2_7_published_scores_judge_alias_collision_rejected():
    # 返工2 #7（review2 第五节 MEDIUM·A）：
    # 三位裁判正确分数均为 0；给第一位实名发布键写 1.0，再给同一裁判索引键 0 写 0.0。
    # 应规范到裁判名并拒绝同一裁判的两条记录（名与索引并存），不能让索引键遮住错误的实名分数。
    d = conv("d0", [1, -1])
    resp_map = {(d.dialog_id, "m0"): resp((1, 1), (1, 1), (1, 1))}  # 三位裁判得分均为 (1-1)/1 = 0
    data = inp([d], ["m0"], resp_map)
    pub_conflict = {
        (d.dialog_id, "m0", "syn_J1"): 1.0,
        (d.dialog_id, "m0", 0): 0.0,
        (d.dialog_id, "m0", 1): 0.0,
        (d.dialog_id, "m0", 2): 0.0,
    }
    out = pl.run_pipeline(data, frozenset(), published_scores=pub_conflict, synthetic=True)
    assert out["status"] == "validation_failed", f"Expected validation_failed, got {out['status']}"
    assert not out["validation"]["ok"]
    assert "main" not in out

    # 即使名与索引给出相同数值，同一裁判出现两条记录也必须拒绝
    pub_dup_same = {
        (d.dialog_id, "m0", "syn_J1"): 0.0,
        (d.dialog_id, "m0", 0): 0.0,
        (d.dialog_id, "m0", 1): 0.0,
        (d.dialog_id, "m0", 2): 0.0,
    }
    rep_same = pl.validate_inputs(data, published_scores=pub_dup_same)
    assert not rep_same.ok

