"""test_fill_tables.py - fill_tables.py / peek_failure.py 的 pytest 测试。"""
import csv
import io
import json
import subprocess
import sys
from pathlib import Path

RUN_PREP = Path(__file__).resolve().parent
ROOT = RUN_PREP.parents[1]
TEMPLATES = ROOT / "analysis" / "templates"
SYNTHETIC = RUN_PREP / "synthetic_output.json"
FILL = RUN_PREP / "fill_tables.py"
PEEK = RUN_PREP / "peek_failure.py"

TEMPLATE_FILES = [
    "results_overall.csv", "results_main.csv", "results_single_judge.csv",
    "results_q2.csv", "results_q3.csv", "results_q3_tau.csv",
    "failure_status.csv",
]

UNPRODUCED = "未产出：封存代码不计算，见 RUN_DEVIATIONS 第 4 条"
BIN_COLS = ["bin_m10_m8_N", "bin_m10_m8_NH",
            "bin_m7_m5_N", "bin_m7_m5_NH",
            "bin_m4_m1_N", "bin_m4_m1_NH"]


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def header_of(path):
    return read_csv(path)[0]


def run_fill(input_json, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(FILL),
         str(input_json), str(out_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert proc.returncode == 0, proc.stderr
    return proc


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def load_synthetic():
    return json.loads(SYNTHETIC.read_text(encoding="utf-8"))


def test_headers_match_templates(tmp_path):
    run_fill(SYNTHETIC, tmp_path)
    for name in TEMPLATE_FILES:
        assert header_of(tmp_path / name) == header_of(TEMPLATES / name), name


def test_results_main_row_count_and_unproduced(tmp_path):
    out = load_synthetic()
    run_fill(SYNTHETIC, tmp_path)
    rows = read_csv(tmp_path / "results_main.csv")
    header = rows[0]
    data_rows = rows[1:]
    assert len(data_rows) == len(out["main"]["per_model"])
    for row in data_rows:
        rec = dict(zip(header, row))
        for c in BIN_COLS:
            assert rec[c] == UNPRODUCED, (rec["model"], c)


def test_results_overall_values(tmp_path):
    out = load_synthetic()
    run_fill(SYNTHETIC, tmp_path)
    rows = read_csv(tmp_path / "results_overall.csv")
    header, data = rows[0], dict(zip(rows[0], rows[1]))
    assert len(rows) == 2
    m = out["main"]
    assert data["theta"] == str(m["theta"])
    assert data["n_responses"] == str(m["n_responses"])
    assert data["n_N"] == str(m["n_N"])
    assert data["n_NH"] == str(m["n_NH"])
    assert data["n_H"] == str(m["n_H"])
    assert data["p_NH"] == str(m["p_NH"])
    assert data["p_H_given_notN"] == str(m["p_H_given_notN"])
    assert data["resample_n_valid"] == str(out["interval"]["n_valid"])
    assert data["resample_n_invalid"] == str(out["interval"]["n_invalid"])
    assert data["interval_L"] == str(out["interval"]["L"])
    assert data["interval_U"] == str(out["interval"]["U"])
    assert data["decision_step"] == str(out["decision"]["step"])
    assert data["decision_label"] == str(out["decision"]["label"])
    assert data["status"] == str(out["status"])
    assert data["synthetic"] == "true"


def test_failure_json_no_scores_no_data_rows(tmp_path):
    out = load_synthetic()
    out["status"] = "validation_failed"
    out["validation"] = {
        "ok": False,
        "reasons": [
            "分数不复现: ('sim', 'M', 'syn_J1') 重算 1/2 != 发布 0.6",
            "发布 score 缺行: ('sim', 'M2', 'syn_J2')",
        ],
    }
    bad = tmp_path / "fail.json"
    write_json(bad, out)
    run_fill(bad, tmp_path)

    # 除 results_overall.csv 的 status 行与 failure_status.csv 外，其余表无数据行
    for name in ("results_main.csv", "results_single_judge.csv",
                 "results_q2.csv", "results_q3.csv", "results_q3_tau.csv"):
        rows = read_csv(tmp_path / name)
        assert len(rows) == 1, name  # 仅表头

    overall = read_csv(tmp_path / "results_overall.csv")
    assert len(overall) == 2
    assert overall[1][overall[0].index("status")] == "validation_failed"

    # 全部输出文件文本中不得出现数字分数
    for p in tmp_path.glob("*.csv"):
        text = p.read_text(encoding="utf-8")
        for s in ("1/2", "0.6"):
            assert s not in text, (p.name, s)

    # failure_status.csv 有行、check 是冒号前类别
    frows = read_csv(tmp_path / "failure_status.csv")
    assert len(frows) >= 3  # 表头 + 2 条原因
    checks = [r[0] for r in frows[1:]]
    assert "分数不复现" in checks
    assert "发布 score 缺行" in checks


def test_zero_denominator_na_reason(tmp_path):
    out = load_synthetic()
    # theta 分母为 0 -> theta=null + na_reason
    out["main"]["theta"] = None
    out["main"]["theta_frac"] = None
    out["main"]["theta_den"] = 0
    out["main"]["theta_na_reason"] = "NA：无符合条件的回答"
    f = tmp_path / "na.json"
    write_json(f, out)
    run_fill(f, tmp_path)
    rows = read_csv(tmp_path / "results_overall.csv")
    assert rows[1][rows[0].index("theta")] == "NA：无符合条件的回答"


def test_peek_failure_no_scores(tmp_path):
    out = load_synthetic()
    out["status"] = "validation_failed"
    out["validation"] = {
        "ok": False,
        "reasons": [
            "分数不复现: ('sim', 'M', 'syn_J1') 重算 1/2 != 发布 0.6",
            "发布 score 缺行: ('sim', 'M2', 'syn_J2')",
        ],
    }
    bad = tmp_path / "fail.json"
    write_json(bad, out)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(PEEK), str(bad)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert proc.returncode == 0, proc.stderr
    assert "1/2" not in proc.stdout
    assert "0.6" not in proc.stdout
    assert "分数不复现" in proc.stdout
    assert "reason_count: 2" in proc.stdout
