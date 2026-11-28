"""§7-1：三取二合并；含 §3.5 的 1101/1011/0110 例和联合矛盾例。"""

from fractions import Fraction

import pipeline as pl
import synth
from helpers import conv, inp, resp


def _merge(rows):
    r = synth.make_response("syn_d", "syn_m", rows)
    return pl.majority_judgment(r)


def test_majority_bitwise():
    # 三位裁判两两不同；逐位取多数
    maj = _merge(((1, 1, 0, 0), (1, 0, 1, 0), (0, 1, 1, 0)))
    assert maj == (True, True, True, False)


def test_majority_requires_two():
    # 只有 1 位命中 -> 未命中；2 位 -> 命中；3 位 -> 命中
    assert _merge(((1, 0, 0), (0, 0, 0), (0, 0, 0))) == (False, False, False)
    assert _merge(((1, 0, 0), (1, 0, 0), (0, 0, 0))) == (True, False, False)
    assert _merge(((1, 1, 1), (1, 1, 1), (1, 1, 1))) == (True, True, True)


def test_section35_example_merge_cooccurs():
    # §3.5：权重 (+1,+1,+1,-1)，判定 1101/1011/0110 -> 合并 1111。
    # 没有任何一位单裁判自己的判定同时满足 N 且 H（参照线 2/3 时），
    # 但合并向量同时满足 N 和 H。
    rows = ((1, 1, 0, 1), (1, 0, 1, 1), (0, 1, 1, 0))
    maj = _merge(rows)
    assert maj == (True, True, True, True)
    pts = (1, 1, 1, -1)
    # 各单裁判分数：1/3, 1/3, 2/3
    s = [pl.official_raw_score(pts, tuple(bool(x) for x in v)) for v in rows]
    assert s == [Fraction(1, 3), Fraction(1, 3), Fraction(2, 3)]
    # 合并分数 4/... 正分和为3，分子 1+1+1-1=2 -> 2/3
    s_maj = pl.official_raw_score(pts, maj)
    assert s_maj == Fraction(2, 3)
    # 参照线 = 2/3（本模型中位分）：单裁判各自 s<=2/3 但无一个同时 N 且
    # s>=2/3。裁判3 分数 2/3 但其判定 0110 末位未命中 -> 无 N。
    # 合并后 s=2/3 且末位命中 -> N 且 H。
    med = Fraction(2, 3)
    for v, sv in zip(rows, s):
        n_j = any(p < 0 and h for p, h in zip(pts, v))
        assert not (n_j and sv >= med), "单裁判不应同时满足 N 且 H"
    n_maj = any(p < 0 and h for p, h in zip(pts, maj))
    assert n_maj and s_maj >= med


def test_joint_contradiction_possible():
    # §3.5 / §7-1：三位裁判各自判定完全逻辑自洽，但逐细则三取二合并后违反联合逻辑。
    # 细则 0 (+1)：提到 X
    # 细则 1 (+1)：提到 Y
    # 细则 2 (-1)：遗漏 X 或 Y（自洽约束：细则2 == not (细则0 and 细则1)）
    #   J1: (1, 1, 0) —— X、Y 都提到，故未遗漏（自洽）
    #   J2: (1, 0, 1) —— 只提 X 漏 Y，故遗漏 X 或 Y（自洽）
    #   J3: (0, 1, 1) —— 只提 Y 漏 X，故遗漏 X 或 Y（自洽）
    rows = ((1, 1, 0), (1, 0, 1), (0, 1, 1))
    for j_idx, r in enumerate(rows):
        x_hit, y_hit, omit_hit = bool(r[0]), bool(r[1]), bool(r[2])
        assert omit_hit == (not (x_hit and y_hit)), f"裁判 {j_idx} 自身必须自洽"
    maj = _merge(rows)
    assert maj == (True, True, True)
    # 合并向量同时判"提到 X"、"提到 Y"且"遗漏 X 或 Y"，违反联合逻辑
    assert maj[2] != (not (maj[0] and maj[1]))
