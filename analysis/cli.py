"""p10c 正式分析入口。

默认模式为 --synthetic（合成数据，纯内存运行，不接触任何外部输入，输出标 synthetic=true）。
真实数据模式 --real 受 gate.check_gate 门禁保护：默认拒绝；放行后依次执行
清单字节数/SHA-256 核对 -> 结构核对 -> 映射装配 -> 验收 -> 正式分析。

用法：
    python -B -I cli.py                  # 默认跑内置合成演示夹具
    python -B -I cli.py --synthetic      # 同上，显式指定合成模式
    python -B -I cli.py --real           # 真实数据（门禁默认拒绝）
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
from fractions import Fraction
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate
import pipeline as pl
import real_io
import synth


def _jsonable(o):
    if isinstance(o, Fraction):
        return float(o)
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(x) for x in o]
    return o


def main(argv: Optional[list[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=False)
    g.add_argument("--synthetic", action="store_true",
                   help="合成演示夹具（默认，纯内存运行，不读任何外部文件）")
    g.add_argument("--real", action="store_true",
                   help="真实数据模式；受封存/放行门禁保护，默认拒绝")
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    if args.real:
        chk = gate.check_gate(root)
        if not chk["allowed"]:
            print(json.dumps(dict(allowed=False, status="gate_rejected",
                                  reasons=chk["reasons"], synthetic=False),
                             ensure_ascii=False, indent=2))
            return 2
        rc, real_out = real_io.run_real_branch(root)
        print(json.dumps(_jsonable(real_out), ensure_ascii=False, indent=2,
                         default=str))
        return rc

    # 合成模式：只用 synth.py 生成的内存数据，不打开任何外部文件
    data = synth.reverse_fixture()
    out = pl.run_pipeline(data, frozenset(), synthetic=True)
    print(json.dumps(_jsonable(out), ensure_ascii=False, indent=2,
                     default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
