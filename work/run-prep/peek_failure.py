"""peek_failure.py - 只打印 status / validation.ok / 原因类别计数，不打印分数正文。

用法：python -X utf8 -I peek_failure.py <输入 JSON>
"""
import json
import sys
from collections import Counter
from pathlib import Path


def reason_category(reason):
    idx = len(reason)
    for ch in ("：", ":"):
        p = reason.find(ch)
        if 0 <= p < idx:
            idx = p
    return reason[:idx].strip()


def run(path):
    out = json.loads(path.read_text(encoding="utf-8"))
    val = out.get("validation") or {}
    reasons = val.get("reasons") or []
    cats = Counter(reason_category(r) for r in reasons)
    print("status: " + str(out.get("status")))
    print("validation.ok: " + str(val.get("ok")))
    print("reason_count: " + str(len(reasons)))
    for cat, n in sorted(cats.items()):
        print("  " + cat + ": " + str(n))
    return 0


def main(argv):
    if len(argv) != 2:
        print("用法: python -X utf8 -I peek_failure.py <输入 JSON>", file=sys.stderr)
        return 2
    return run(Path(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
