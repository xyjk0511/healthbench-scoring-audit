"""测试共用合成夹具构造。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pipeline as pl  # noqa: E402
import synth  # noqa: E402


def conv(did, points, **kw):
    return synth.make_conversation(f"syn_{did}", points, **kw)


def inp(dialogs, models, responses=None, judges=("syn_J1", "syn_J2", "syn_J3")):
    return synth.make_input(dialogs, models, judges=judges,
                            responses=responses)


def jvec(*bits):
    """三位裁判同一判定的便捷构造：jm(a,b,...) -> 三条相同布尔行。"""
    return None  # placeholder; use resp() below


def resp(*rows):
    """resp([1,0,1],[1,1,0],[0,1,0]) -> 三位裁判判定元组。"""
    return tuple(tuple(bool(x) for x in r) for r in rows)
