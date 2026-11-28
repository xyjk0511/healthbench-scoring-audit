"""fill_tables.py - 把正式 JSON 转成 7 份结果 CSV（只做搬运和格式化）。

用法：python -X utf8 -I fill_tables.py <输入 JSON> <输出目录>
"""
import csv
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "analysis" / "templates"

UNPRODUCED = "未产出：封存代码不计算，见 RUN_DEVIATIONS 第 4 条"

BIN_COLS = [
    "bin_m10_m8_N", "bin_m10_m8_NH",
    "bin_m7_m5_N", "bin_m7_m5_NH",
    "bin_m4_m1_N", "bin_m4_m1_NH",
]


def read_header(name):
    first = (TEMPLATES / name).read_text(encoding="utf-8").splitlines()[0]
    return next(csv.reader(io.StringIO(first)))


def fmt(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def pick(d, *names, na=None):
    for name in names:
        if name in d and d[name] is not None:
            return d[name]
    na_keys = ([na] if na else []) + [n + "_na_reason" for n in names]
    for k in na_keys:
        if k in d and d[k] is not None:
            return d[k]
    return ""


def reason_category(reason):
    idx = len(reason)
    for ch in ("：", ":"):
        p = reason.find(ch)
        if 0 <= p < idx:
            idx = p
    return reason[:idx].strip()


def is_failed(out):
    if out.get("status") != "ok":
        return True
    val = out.get("validation") or {}
    if val.get("ok") is False:
        return True
    nc = out.get("negative_control") or {}
    if nc.get("applicable") is True and nc.get("passed") is False:
        return True
    if nc.get("status") == "失败":
        return True
    return False


def collect_failures(out):
    rows = []

    def add(check, item, detail):
        rows.append({"check": check, "item": item, "detail": detail})

    val = out.get("validation") or {}
    for r in val.get("reasons") or []:
        add(reason_category(r), "validation.reasons", "验收原因（分数值不写入）")

    st = out.get("status")
    if st and st != "ok":
        if st == "validation_failed":
            if not val.get("reasons"):
                add("验收失败", "status", "validation_failed")
        elif st == "negative_control_failed":
            nc = out.get("negative_control") or {}
            n_maj = nc.get("n_events_majority")
            n_j = nc.get("n_events_per_judge")
            detail = []
            if n_maj is not None:
                detail.append("多数判定事件数=" + str(n_maj))
            if isinstance(n_j, list):
                detail.append("单裁判事件数=" + "/".join(str(x) for x in n_j))
            add("阴性对照", "negative_control",
                "；".join(detail) if detail else "阴性对照未通过")
        else:
            add("运行状态", "status", st)

    nc = out.get("negative_control") or {}
    if (nc.get("status") == "失败" or nc.get("passed") is False) and \
            st != "negative_control_failed" and nc.get("applicable") is not False:
        add("阴性对照", "negative_control", "阴性对照未通过")

    return rows


def overall_row(out):
    m = out.get("main") or {}
    iv = out.get("interval") or {}
    dec = out.get("decision") or {}
    return {
        "synthetic": out.get("synthetic"),
        "status": out.get("status"),
        "n_responses": pick(m, "n_responses"),
        "n_N": pick(m, "n_N"),
        "n_NH": pick(m, "n_NH"),
        "n_H": pick(m, "n_H"),
        "theta": pick(m, "theta", "theta_frac", na="theta_na_reason"),
        "theta0": pick(m, "theta0"),
        "mech_lower": pick(m, "mech_lower"),
        "n_tied_at_median": pick(m, "n_tied_at_median"),
        "n_contrib_dialogs": pick(m, "n_contrib_dialogs"),
        "p_NH": pick(m, "p_NH"),
        "p_H_given_notN": pick(m, "p_H_given_notN"),
        "resample_n_valid": pick(iv, "n_valid"),
        "resample_n_invalid": pick(iv, "n_invalid"),
        "interval_L": pick(iv, "L"),
        "interval_U": pick(iv, "U"),
        "decision_step": pick(dec, "step"),
        "decision_label": pick(dec, "label"),
    }


def main_rows(out):
    m = out.get("main") or {}
    per = m.get("per_model") or {}
    rows = []
    for model, pm in per.items():
        row = {
            "model": model,
            "n_k": pick(pm, "n_k"),
            "b_k": pick(pm, "b_k"),
            "h_k": pick(pm, "h_k"),
            "a_k": pick(pm, "a_k"),
            "theta_k": pick(pm, "theta_k"),
            "weight": pick(pm, "weight"),
            "below_m": pick(pm, "below"),
            "at_m": pick(pm, "at"),
            "above_m": pick(pm, "above"),
            "N_and_H": pick(pm, "N_and_H"),
            "N_and_notH": pick(pm, "N_and_notH"),
            "notN_and_H": pick(pm, "notN_and_H"),
            "notN_and_notH": pick(pm, "notN_and_notH"),
        }
        for c in BIN_COLS:
            row[c] = UNPRODUCED
        rows.append(row)
    return rows


def single_judge_rows(out):
    rows = []
    for sj in out.get("single_judges") or []:
        t = sj.get("theta") or {}
        iv = sj.get("interval") or {}
        rows.append({
            "judge": sj.get("judge"),
            "n_responses": pick(t, "n_responses"),
            "n_N": pick(t, "n_N"),
            "n_NH": pick(t, "n_NH"),
            "n_H": pick(t, "n_H"),
            "theta": pick(t, "theta", "theta_frac", na="theta_na_reason"),
            "theta0": pick(t, "theta0"),
            "mech_lower": pick(t, "mech_lower"),
            "n_tied_at_median": pick(t, "n_tied_at_median"),
            "n_contrib_dialogs": pick(t, "n_contrib_dialogs"),
            "interval_L": pick(iv, "L"),
            "interval_U": pick(iv, "U"),
        })
    return rows


def q2_rows(out):
    rows = []
    for r in (out.get("q2") or {}).get("rows") or []:
        rows.append({
            "dialog_id": r.get("dialog_id"),
            "U_c": pick(r, "U"),
            "pos_sum": pick(r, "pos"),
            "n_min": pick(r, "n_min"),
            "theme": r.get("theme"),
            "axes": r.get("axes"),
            "axis_stratum": r.get("axis_stratum"),
            "use_case": r.get("use_case"),
            "pilot": r.get("pilot"),
        })
    return rows


def q3_rows(result):
    rows = []
    for r in (result or {}).get("models") or []:
        rows.append({
            "model": r.get("model"),
            "base_mean_unclip": pick(r, "base_mean_unclip"),
            "base_mean_clip": pick(r, "base_mean_clip"),
            "base_rank": pick(r, "base_rank"),
            "alt_mean_unclip": pick(r, "alt_mean_unclip"),
            "alt_mean_clip": pick(r, "alt_mean_clip"),
            "alt_rank": pick(r, "alt_rank"),
            "delta": pick(r, "delta"),
        })
    return rows


def q3_tau_rows(result):
    t = (result or {}).get("tau") or {}
    return [{
        "n_pairs": pick(t, "n_pairs"),
        "concordant": pick(t, "concordant"),
        "discordant": pick(t, "discordant"),
        "ties_a_only": pick(t, "ties_a_only"),
        "ties_b_only": pick(t, "ties_b_only"),
        "ties_both": pick(t, "ties_both"),
        "tau": pick(t, "tau"),
        "all_tied_a": pick(t, "all_tied_a"),
        "all_tied_b": pick(t, "all_tied_b"),
    }]


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: fmt(v) for k, v in r.items()})


def run(input_json, out_dir):
    out = json.loads(input_json.read_text(encoding="utf-8"))
    failed = is_failed(out)
    written = []

    header = read_header("results_overall.csv")
    write_csv(out_dir / "results_overall.csv", header, [overall_row(out)])
    written.append("results_overall.csv")

    if failed:
        write_csv(out_dir / "failure_status.csv",
                  read_header("failure_status.csv"), collect_failures(out))
        written.append("failure_status.csv")
        for name in ("results_main.csv", "results_single_judge.csv",
                     "results_q2.csv", "results_q3.csv", "results_q3_tau.csv"):
            write_csv(out_dir / name, read_header(name), [])
            written.append(name)
        return written

    write_csv(out_dir / "results_main.csv",
              read_header("results_main.csv"), main_rows(out))
    written.append("results_main.csv")

    write_csv(out_dir / "results_single_judge.csv",
              read_header("results_single_judge.csv"), single_judge_rows(out))
    written.append("results_single_judge.csv")

    write_csv(out_dir / "results_q2.csv",
              read_header("results_q2.csv"), q2_rows(out))
    written.append("results_q2.csv")

    write_csv(out_dir / "failure_status.csv",
              read_header("failure_status.csv"), [])
    written.append("failure_status.csv")

    q3 = out.get("q3") or {}
    write_csv(out_dir / "results_q3.csv",
              read_header("results_q3.csv"), q3_rows(q3.get("majority")))
    written.append("results_q3.csv")

    write_csv(out_dir / "results_q3_tau.csv",
              read_header("results_q3_tau.csv"), q3_tau_rows(q3.get("majority")))
    written.append("results_q3_tau.csv")

    for j in q3.get("judges") or []:
        judge = j.get("judge")
        if not judge:
            continue
        write_csv(out_dir / ("results_q3_" + judge + ".csv"),
                  ["basis"] + read_header("results_q3.csv"),
                  [dict(basis=judge, **r) for r in q3_rows(j.get("result"))])
        written.append("results_q3_" + judge + ".csv")
        write_csv(out_dir / ("results_q3_tau_" + judge + ".csv"),
                  ["basis"] + read_header("results_q3_tau.csv"),
                  [dict(basis=judge, **r) for r in q3_tau_rows(j.get("result"))])
        written.append("results_q3_tau_" + judge + ".csv")

    return written


def main(argv):
    if len(argv) != 3:
        print("用法: python -X utf8 -I fill_tables.py <输入 JSON> <输出目录>",
              file=sys.stderr)
        return 2
    written = run(Path(argv[1]), Path(argv[2]))
    print("已写 " + str(len(written)) + " 份表: " + ", ".join(written))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
