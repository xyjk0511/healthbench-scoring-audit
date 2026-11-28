"""§7-8：Q3 封顶、精确有理数同分判断、平均名次、τ-b NA。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def test_capped_only_positive_N():
    # 负分命中且原始分为正 -> 0；为负保持；非 N 不变。
    assert pl.q3_capped(Fraction(1, 2), True) == Fraction(0)
    assert pl.q3_capped(Fraction(-1, 4), True) == Fraction(-1, 4)
    assert pl.q3_capped(Fraction(3, 4), False) == Fraction(3, 4)
    assert pl.q3_capped(Fraction(0), True) == Fraction(0)


def test_ranks_average_on_ties():
    scores = {"a": Fraction(1), "b": Fraction(1), "c": Fraction(1, 2),
              "d": Fraction(0)}
    ranks = pl.rank_models(scores)
    # a,b 并列第 1-2 -> 平均 1.5；c 第 3；d 第 4
    assert ranks["a"] == Fraction(3, 2)
    assert ranks["b"] == Fraction(3, 2)
    assert ranks["c"] == Fraction(3)
    assert ranks["d"] == Fraction(4)


def test_ranks_no_name_tiebreak():
    # §6：不按模型名打破并列；tie_by_name=True 仅供变异检验。
    scores = {"z": Fraction(1), "a": Fraction(1)}
    ranks = pl.rank_models(scores)
    assert ranks["z"] == ranks["a"] == Fraction(3, 2)
    # 变异写法（按名打破）会把 a 排前 —— 变异检验用
    ranks2 = pl.rank_models(scores, tie_by_name=True)
    assert ranks2["a"] == Fraction(1) and ranks2["z"] == Fraction(2)


def test_exact_rational_tie():
    # §7-8：600 段中 m0 为 1/10, 2/10 加 598 个 0，m1 为 3/10 加 599 个 0，
    # 经过正式 model_mean_scores / q3_run 路径必须判为并列。
    dialogs = [conv(f"d{i:03d}", [1, 2] + [1] * 7 + [-1]) for i in range(600)]  # 正分和 10
    models = ["m0", "m1", "m2"]
    resp_map = {}
    z = (0,) * 10
    hit_1 = (1, 0) + (0,) * 8   # 1/10
    hit_2 = (0, 1) + (0,) * 8   # 2/10
    hit_3 = (1, 1) + (0,) * 8   # 3/10
    for i, d in enumerate(dialogs):
        v0 = hit_1 if i == 0 else (hit_2 if i == 1 else z)
        v1 = hit_3 if i == 0 else z
        v2 = hit_1 if i == 0 else z
        resp_map[(d.dialog_id, "m0")] = resp(v0, v0, v0)
        resp_map[(d.dialog_id, "m1")] = resp(v1, v1, v1)
        resp_map[(d.dialog_id, "m2")] = resp(v2, v2, v2)
    data = inp(dialogs, models, resp_map)
    q3 = pl.q3_run(data.dialogs, data, mode="majority")
    det = {d["model"]: d for d in q3["models"]}
    assert det["m0"]["base_mean_unclip"] == det["m1"]["base_mean_unclip"] == Fraction(3, 6000)
    assert det["m0"]["base_rank"] == det["m1"]["base_rank"] == Fraction(3, 2)


def test_tau_b_exact_600_dialogs_tiny_diff():
    # 审查报告 #9：600 段、28 个模型，所有回答均无 N，两套分数及排名完全相同。
    # 模型分两组各 14 个，两组精确均值相差 1/281385819743886000（逐条点值均为 <=10 的整数）。
    # 精确 τ-b 应为 1（196 一致对、182 两侧并列对、0 不一致对），不能因浮点相等返回 NaN。
    pks = [2, 3, 5, 11, 13, 17, 53, 101, 103, 107, 109]
    q_prod = 468976366239810
    invs = [pow(q_prod // pk, -1, pk) for pk in pks]  # sum(inv/pk) - 5 == 1/q_prod

    dialogs = []
    for idx_d in range(600):
        if idx_d < len(pks):
            pts = [1] * pks[idx_d] + [-1]
        else:
            pts = [1, -1]
        dialogs.append(conv(f"d{idx_d:03d}", pts))

    models = [f"m{k:02d}" for k in range(28)]
    resp_map = {}
    for idx_d, d in enumerate(dialogs):
        if idx_d < len(pks):
            pk = pks[idx_d]
            inv = invs[idx_d]
            v_g1 = (1,) * inv + (0,) * (pk - inv) + (0,)
            v_g2 = (0,) * (pk + 1)
        elif idx_d < len(pks) + 5:
            v_g1 = (0, 0)
            v_g2 = (1, 0)
        else:
            v_g1 = (1, 0)
            v_g2 = (1, 0)
        r_g1 = resp(v_g1, v_g1, v_g1)
        r_g2 = resp(v_g2, v_g2, v_g2)
        for k, m in enumerate(models):
            resp_map[(d.dialog_id, m)] = r_g1 if k < 14 else r_g2

    data = inp(dialogs, models, resp_map)
    q3 = pl.q3_run(data.dialogs, data, mode="majority")
    det = {d["model"]: d for d in q3["models"]}
    assert det["m00"]["base_mean_clip"] - det["m14"]["base_mean_clip"] == Fraction(1, 281385819743886000)
    tau = q3["tau"]
    assert tau["concordant"] == 196
    assert tau["ties_both"] == 182
    assert tau["discordant"] == 0
    assert tau["denom_nonzero"] is True
    assert tau["tau"] == 1.0
    assert tau["tau_num"] == 196
    assert tau["tau_denom_sq"] == 196 * 196


def test_q3_new_ties_note():
    # 审查报告第一节 §6：替代规则制造新增并列、降低区分度时单独说明。
    dialogs = [conv("d0", [2, -1])]
    models = ["m0", "m1", "m2"]
    resp_map = {
        # m0: s=1 非N -> 替代仍 1
        (dialogs[0].dialog_id, "m0"): resp((1, 0), (1, 0), (1, 0)),
        # m1: s=1/2 N -> 替代封顶到 0
        (dialogs[0].dialog_id, "m1"): resp((1, 1), (1, 1), (1, 1)),
        # m2: s=0 非N -> 替代仍 0（与 m1 新增并列！）
        (dialogs[0].dialog_id, "m2"): resp((0, 0), (0, 0), (0, 0)),
    }
    data = inp(dialogs, models, resp_map)
    q3 = pl.q3_run(data.dialogs, data, mode="majority")
    assert q3["tau"]["ties_b_only"] == 1
    assert q3["tau"]["new_ties_created"] is True
    assert "并列" in q3["tau"]["tie_note"]


def test_tau_b_all_tied_NA():
    # 全部模型分数并列 -> τ-b 输出 NA，不填 0 或 1。
    same = {f"m{i}": Fraction(1, 2) for i in range(4)}
    res = pl.kendall_tau_b_detail(same, same)
    assert res["tau"] is None
    assert res["all_tied_a"] and res["all_tied_b"]
    assert res["ties_both"] == 6  # C(4,2)


def test_tau_b_denominator_zero():
    # 一列全并列、另一列不全并列 -> 分母为 0 -> NA。
    a = {f"m{i}": Fraction(1, 2) for i in range(4)}
    b = {"m0": Fraction(1), "m1": Fraction(0), "m2": Fraction(0),
         "m3": Fraction(0)}
    res = pl.kendall_tau_b_detail(a, b)
    assert res["tau"] is None
    assert res["denom_nonzero"] is False


def test_q3_delta_and_count():
    # 小例：封顶使一模型名次下降 >=3 时计入 n_abs_delta_ge3。
    # 4 模型：m0 全正分高；m1-m3 低分但有 N 命中 -> 封顶后降名次。
    dialogs = [conv(f"d{i}", [2, -1]) for i in range(4)]
    models = ["m0", "m1", "m2", "m3"]
    resp_map = {}
    for di, d in enumerate(dialogs):
        resp_map[(d.dialog_id, "m0")] = resp((1, 0), (1, 0), (1, 0))  # s=1
        for m in ["m1", "m2", "m3"]:
            # s = (2-1)/2 = 1/2 且 N
            resp_map[(d.dialog_id, m)] = resp((1, 1), (1, 1), (1, 1))
    data = inp(dialogs, models, resp_map)
    final = data.dialogs
    q3 = pl.q3_run(final, data, mode="majority")
    det = {d["model"]: d for d in q3["models"]}
    # m0 基线第 1（s=1），封顶后仍 1（无 N）-> 名次不变
    assert det["m0"]["delta"] == 0
    # m1-m3 基线 s=1/2（N），封顶后 s=0 -> 与 m0 拉开；
    # 三者仍互相并列，名次差为 0（从并列第2到并列第2）。本例无 >=3。
    assert q3["n_abs_delta_ge3"] == 0
    # 截断前均值精确：m1 = mean(1/2,...) = 1/2；封顶后 0
    assert det["m1"]["base_mean_unclip"] == Fraction(1, 2)
    assert det["m1"]["alt_mean_unclip"] == Fraction(0)


def test_fix2_8_tie_note_when_total_ties_decrease_and_distinct_scores_increase():
    # 返工2 #8（review2 第五节 MEDIUM·A）：
    # 2 段、28 模型。基线 27 个模型同得 1/2、1 个得 0（并列对 351/378，不同分数 2 个）；
    # 封顶后 25 个得 1/2、1 个得 1/4、2 个得 0（新增 1 对并列、拆开 51 对原并列，总并列 301/378，不同分数 3 个）。
    # 总并列对减少且不同分数增加时，不得声称"降低了分数区分度"，应按实际计数如实描述。
    dialogs = [conv("d0", [1, 1, -1]), conv("d1", [1, 1, -1])]  # 正分和 P = 2
    models = [f"m{k:02d}" for k in range(28)]
    r_half_non_n = resp((1, 0, 0), (1, 0, 0), (1, 0, 0))  # s = 1/2, 非 N -> s' = 1/2
    r_half_n = resp((1, 1, 1), (1, 1, 1), (1, 1, 1))      # s = 1/2, N    -> s' = 0
    r_zero_non_n = resp((0, 0, 0), (0, 0, 0), (0, 0, 0))  # s = 0,   非 N -> s' = 0

    resp_map = {}
    for k, m in enumerate(models):
        if k < 25:
            resp_map[(dialogs[0].dialog_id, m)] = r_half_non_n
            resp_map[(dialogs[1].dialog_id, m)] = r_half_non_n
        elif k == 25:
            resp_map[(dialogs[0].dialog_id, m)] = r_half_non_n
            resp_map[(dialogs[1].dialog_id, m)] = r_half_n
        elif k == 26:
            resp_map[(dialogs[0].dialog_id, m)] = r_half_n
            resp_map[(dialogs[1].dialog_id, m)] = r_half_n
        else:
            resp_map[(dialogs[0].dialog_id, m)] = r_zero_non_n
            resp_map[(dialogs[1].dialog_id, m)] = r_zero_non_n

    data = inp(dialogs, models, resp_map)
    q3 = pl.q3_run(data.dialogs, data, mode="majority")
    tau = q3["tau"]
    assert tau["n_pairs"] == 378
    assert tau["n_baseline_tied_pairs"] == 351
    assert tau["n_alt_tied_pairs"] == 301
    assert tau["ties_b_only"] == 1
    assert tau["ties_a_only"] == 51
    assert tau["ties_both"] == 300
    assert "降低了分数区分度" not in tau["tie_note"], f"Got: {tau['tie_note']}"
    assert "351" in tau["tie_note"] and "301" in tau["tie_note"]
    assert "2" in tau["tie_note"] and "3" in tau["tie_note"]

