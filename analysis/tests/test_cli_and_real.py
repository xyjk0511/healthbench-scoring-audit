"""CLI、审计钩子、代码摘要与正式分支（清单->结构核对->装配->验收->分析）测试。
对应审查报告 #2、#3、#14、#15。所有临时合成文件均写入 pytest tmp_path（由 --basetemp 指向 p10c-scratch）。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import gate

HERE = Path(__file__).resolve().parent
ANALYSIS_DIR = HERE.parent
REPO_ROOT = ANALYSIS_DIR.parent


def _subproc_env(tmp_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["TMP"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMPDIR"] = str(tmp_dir)
    return env


def test_cli_no_args_runs_synthetic_by_default(tmp_path: Path):
    # 审查报告 #15：无参数执行 CLI 应按文档默认运行合成演示，退出 0，且先输出原样本 main 再输出 decision。
    proc = subprocess.run(
        [sys.executable, "-B", "-I", str(ANALYSIS_DIR / "cli.py")],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["synthetic"] is True
    keys = list(payload.keys())
    assert keys.index("main") < keys.index("decision")


def test_synthetic_rejects_pilot_ids_and_audit_hook(tmp_path: Path):
    # 审查报告 #2：
    # 1) 公开参数去掉 --pilot-ids，传入 --pilot-ids 应被参数解析器拒绝且不打开该文件；
    # 2) 合成模式在 sys.addaudithook 下不打开 analysis/ 与 evidence/pilot_ids.txt 以外的任何文件。
    sentinel = tmp_path / "do_not_open.jsonl"
    sentinel.write_text('{"secret": 1}\n', encoding="utf8")

    probe_reject = f"""
import sys
from pathlib import Path
opened = []
sentinel = Path({str(sentinel)!r}).resolve()
def hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, Path)):
        try:
            p = Path(os.fsdecode(args[0])).resolve()
            if p == sentinel:
                opened.append(str(p))
        except Exception:
            pass
import os
sys.addaudithook(hook)
sys.path.insert(0, {str(ANALYSIS_DIR)!r})
import cli
sys.argv = ["cli.py", "--synthetic", "--pilot-ids", {str(sentinel)!r}]
try:
    rc = cli.main()
except SystemExit as e:
    rc = e.code
assert not opened, f"Sentinel was opened: {{opened}}"
assert rc != 0, "Expected --pilot-ids to be rejected"
"""
    p1 = subprocess.run(
        [sys.executable, "-B", "-I", "-c", probe_reject],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert p1.returncode == 0, p1.stderr + p1.stdout

    probe_audit = f"""
import os, sys, io, contextlib, locale, secrets
import numpy.random, numpy.ma
from pathlib import Path
analysis_dir = Path({str(ANALYSIS_DIR)!r}).resolve()
pilot_file = Path({str(REPO_ROOT / 'evidence' / 'pilot_ids.txt')!r}).resolve()
sys.path.insert(0, str(analysis_dir))
import cli  # 完成解释器与依赖模块导入后，监控合成模式运行期间的所有文件打开

disallowed = []
def hook(event, args):
    if event == "open" and args:
        target = args[0]
        if isinstance(target, int):
            return
        p = Path(os.fsdecode(target)).resolve()
        if p == pilot_file or analysis_dir in p.parents or p == analysis_dir:
            return
        disallowed.append(str(p))

sys.argv = ["cli.py", "--synthetic"]
buf = io.StringIO()
sys.addaudithook(hook)
with contextlib.redirect_stdout(buf):
    rc = cli.main()
assert rc == 0, f"Unexpected rc={{rc}}"
assert not disallowed, f"Disallowed files opened in synthetic mode: {{disallowed}}"
"""
    p2 = subprocess.run(
        [sys.executable, "-B", "-I", "-c", probe_audit],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert p2.returncode == 0, p2.stderr + p2.stdout


def test_gate_digest_ignores_pycache_and_test_outputs(tmp_path: Path):
    # 审查报告 #14：干净副本普通导入一次生成 __pycache__/*.pyc 或更新 TEST_OUTPUT_*.txt，代码摘要不得改变。
    work = tmp_path / "clean_copy"
    shutil.copytree(
        ANALYSIS_DIR,
        work / "analysis",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    d_before = gate.sha256_tree(work / "analysis")

    # 不带 -B 导入本地 spec.py，促使默认 Python 生成 __pycache__/spec.*.pyc
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            f"import sys; sys.path.insert(0, {str(work / 'analysis')!r}); import spec",
        ],
        capture_output=True,
        text=True,
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr
    pyc_files = list((work / "analysis").rglob("*.pyc"))
    assert len(pyc_files) >= 1, "普通导入应生成 .pyc 以验证排除逻辑"
    (work / "analysis" / "TEST_OUTPUT_default.txt").write_text("changed timing\n", encoding="utf8")

    d_after = gate.sha256_tree(work / "analysis")
    assert d_before == d_after


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _build_synthetic_real_workspace(tmp_path: Path, n_psych_dialogs: int = 611) -> Path:
    """在 tmp_path 下构建一套与 input_schema.json 完全一致的合成正式目录（默认 611 段 Psych 对话）。"""
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "PREREG.md", ws / "PREREG.md")
    shutil.copytree(
        ANALYSIS_DIR,
        ws / "analysis",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (ws / "evidence").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "evidence" / "pilot_ids.txt", ws / "evidence" / "pilot_ids.txt")

    pilot_lines = [
        x.strip()
        for x in (ws / "evidence" / "pilot_ids.txt").read_text(encoding="utf8").splitlines()
        if x.strip()
    ]
    pilot_inter = pilot_lines[:4]     # 与 Psych 交集的 4 段试点
    pilot_main_only = pilot_lines[4:]  # 其余 46 段仅在主库不在 Psych

    n_nonpilot = n_psych_dialogs - len(pilot_inter)
    psych_nonpilot = [f"syn_psych_{i:03d}" for i in range(n_nonpilot)]  # 1 段无负项 + 其余含负项
    psych_dialogs = pilot_inter + psych_nonpilot                        # 默认共 611 段 Psych 对话
    models = [f"syn_m{k:02d}" for k in range(28)]
    judges = ["syn_J1", "syn_J2", "syn_J3"]

    # 1. 主库 healthbench_full.jsonl（含全部 50 段试点 + Psych 对话）
    (ws / "data" / "raw").mkdir(parents=True, exist_ok=True)
    hb_rows = []
    for did in pilot_inter:
        hb_rows.append({
            "prompt_id": did,
            "prompt": [{"role": "user", "content": "q"}],
            "rubrics": [
                {"criterion": "pos", "points": 10, "tags": ["axis:accuracy"]},
                {"criterion": "neg", "points": -2, "tags": ["axis:safety"]},
            ],
            "example_tags": ["theme:psych"],
            "ideal_completions_data": None,
            "canary": "syn",
        })
    for idx_d, did in enumerate(psych_nonpilot):
        if idx_d == 0:
            # 无负项对话（供 §3.2 阴性对照检查）
            rubs = [{"criterion": "pos1", "points": 5, "tags": ["axis:accuracy"]}]
        elif idx_d == 1:
            # 跨轴并列最负项
            rubs = [
                {"criterion": "pos1", "points": 10, "tags": ["axis:accuracy"]},
                {"criterion": "neg1", "points": -4, "tags": ["axis:safety"]},
                {"criterion": "neg2", "points": -4, "tags": ["axis:completeness"]},
            ]
        else:
            rubs = [
                {"criterion": "pos1", "points": 3, "tags": ["axis:accuracy"]},
                {"criterion": "neg1", "points": -1, "tags": ["axis:safety"]},
            ]
        hb_rows.append({
            "prompt_id": did,
            "prompt": [{"role": "user", "content": "q"}],
            "rubrics": rubs,
            "example_tags": ["theme:psych"],
            "ideal_completions_data": None,
            "canary": "syn",
        })
    for did in pilot_main_only:
        hb_rows.append({
            "prompt_id": did,
            "prompt": [{"role": "user", "content": "q"}],
            "rubrics": [
                {"criterion": "pos", "points": 8, "tags": ["axis:completeness"]},
                {"criterion": "neg", "points": -3, "tags": ["axis:completeness"]},
            ],
            "example_tags": ["theme:general"],
            "ideal_completions_data": None,
            "canary": "syn",
        })

    hb_path = ws / "data" / "raw" / "healthbench_full.jsonl"
    hb_path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in hb_rows),
        encoding="utf8",
    )
    hb_map = {r["prompt_id"]: r for r in hb_rows}

    # 2. Psych responses & grades
    (ws / "data" / "responses").mkdir(parents=True, exist_ok=True)
    (ws / "data" / "grades").mkdir(parents=True, exist_ok=True)
    resp_lines: list[str] = []
    grade_lines: list[str] = []
    grade_tail_cache: dict[tuple[tuple[int, ...], bool], str] = {}
    for did in psych_dialogs:
        rubs = hb_map[did]["rubrics"]
        pts_sig = tuple(x["points"] for x in rubs)
        pos_sum = sum(p for p in pts_sig if p > 0)
        for mi, m in enumerate(models):
            resp_lines.append(f'{{"prompt_id": "{did}", "model": "{m}"}}\n')
            for ji, jid in enumerate(judges):
                neg_hit = (mi % 2 == 0) and (ji < 2)
                ck = (pts_sig, neg_hit)
                tail = grade_tail_cache.get(ck)
                if tail is None:
                    if len(pts_sig) == 1:
                        hits = [True]
                    else:
                        hits = [True, neg_hit] + [False] * (len(pts_sig) - 2)
                    achieved = sum(p for p, h in zip(pts_sig, hits) if h)
                    score_float = achieved / pos_sum
                    tail = f'"criteria_met": {json.dumps(hits)}, "score": {json.dumps(score_float)}}}'
                    grade_tail_cache[ck] = tail
                grade_lines.append(
                    f'{{"prompt_id": "{did}", "model": "{m}", "judge": "{jid}", {tail}\n'
                )

    resp_path = ws / "data" / "responses" / "train.jsonl"
    grade_path = ws / "data" / "grades" / "train.jsonl"
    resp_path.write_text("".join(resp_lines), encoding="utf8")
    grade_path.write_text("".join(grade_lines), encoding="utf8")

    # 3. Professional zip
    prof_rows = [
        {
            "id": "syn_hbp_1",
            "use_case": "clinical_reasoning",
            "rubric_items": [
                {"criterion_text": "good", "points": 10},
                {"criterion_text": "bad", "points": -5},
            ],
        },
        {
            "id": "syn_hbp_2",
            "use_case": "patient_education",
            "rubric_items": [{"criterion_text": "only_pos", "points": 6}],
        },
    ]
    prof_bytes = "".join(json.dumps(r) + "\n" for r in prof_rows).encode("utf8")
    zip_path = ws / "data" / "raw" / "hbp_assets.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("healthbench_professional_eval.jsonl", prof_bytes)

    def _file_entry(rel: str) -> dict:
        p = ws / rel
        b = p.read_bytes()
        return {"path": rel, "bytes": len(b), "sha256": _sha256_bytes(b)}

    zip_entry = _file_entry("data/raw/hbp_assets.zip")
    zip_entry["member"] = "healthbench_professional_eval.jsonl"
    zip_entry["member_bytes"] = len(prof_bytes)
    zip_entry["member_sha256"] = _sha256_bytes(prof_bytes)

    manifest = {
        "files": {
            "healthbench_full": _file_entry("data/raw/healthbench_full.jsonl"),
            "psych_responses": _file_entry("data/responses/train.jsonl"),
            "psych_grades": _file_entry("data/grades/train.jsonl"),
            "hbp_zip": zip_entry,
            "pilot_ids": _file_entry("evidence/pilot_ids.txt"),
        },
        "rosters": {
            "expected_dialogs": psych_dialogs,
            "expected_models": models,
            "expected_judges": judges,
            "pilot_psych_intersection": pilot_inter,
        },
    }
    manifest_path = ws / "INPUT_MANIFEST.sha256"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf8")

    _reseal_workspace(ws)
    return ws


def _reseal_workspace(ws: Path) -> None:
    digests = {
        "PREREG.md": gate.sha256_file(ws / "PREREG.md"),
        "analysis": gate.sha256_tree(ws / "analysis"),
        "INPUT_MANIFEST.sha256": gate.sha256_file(ws / "INPUT_MANIFEST.sha256"),
    }
    rec = {"timestamp": "2026-11-25T00:00:00Z", "sha256": digests}
    (ws / "SEAL_RECORD.json").write_text(json.dumps(rec, indent=2), encoding="utf8")
    (ws / "AUTHOR_RELEASE.json").write_text(json.dumps(rec, indent=2), encoding="utf8")


def test_real_branch_full_success(tmp_path: Path):
    # 审查报告 #3：清单核对 -> 结构核对 -> 装配 -> 验收 -> 分析全链路通过（611 段固定规模）
    assert (ANALYSIS_DIR / "input_schema.json").exists(), "缺 analysis/input_schema.json"
    ws = _build_synthetic_real_workspace(tmp_path)
    proc = subprocess.run(
        [sys.executable, "-B", "-I", str(ws / "analysis" / "cli.py"), "--real"],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    out = json.loads(proc.stdout)
    assert out["synthetic"] is False
    assert out["status"] == "ok"
    assert out["validation"]["ok"] is True
    assert out["negative_control"]["n_dialogs_without_negative"] == 1
    assert out["population"]["n_total_dialogs"] == 611
    assert out["population"]["n_pilot_excluded"] == 4
    assert out["population"]["n_final_dialogs"] == 606
    # Q2 用主库全量（50 试点 + 606 含负项非试点 = 656 段适用对话），含全部 50 段试点！
    assert out["q2"]["summary"]["n"] == 656
    assert out["q2"]["n_pilot_in_applicable"] == 50
    assert out["q2"]["by_axis"]["跨轴并列"]["n"] == 1
    assert out["q2"]["professional"]["summary"]["n"] == 1
    assert out["q2"]["professional"]["by_use_case"]["clinical_reasoning"]["n"] == 1


def test_real_branch_stops_on_bytes_mismatch(tmp_path: Path):
    # 审查报告 #3：输入文件字节数不符即停止并写失败状态，不做任何计算。
    ws = _build_synthetic_real_workspace(tmp_path)
    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    manifest["files"]["psych_grades"]["bytes"] += 10
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    proc = subprocess.run(
        [sys.executable, "-B", "-I", str(ws / "analysis" / "cli.py"), "--real"],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode != 0
    out = json.loads(proc.stdout)
    assert out["status"] == "manifest_failed"
    assert any("字节" in r for r in out["reasons"])
    assert "main" not in out


def test_real_branch_stops_on_sha256_mismatch(tmp_path: Path):
    # 审查报告 #3：输入文件字节数相同但 SHA-256 摘要不符即停止并写失败状态。
    ws = _build_synthetic_real_workspace(tmp_path)
    g_path = ws / "data" / "grades" / "train.jsonl"
    raw = bytearray(g_path.read_bytes())
    # 等长改动 1 个字节（把某处 '1' 改成 '2' 或翻转最后一个换行前的字符）
    idx_pos = raw.find(b"syn_m00")
    raw[idx_pos + 6] = ord("9")
    g_path.write_bytes(bytes(raw))

    proc = subprocess.run(
        [sys.executable, "-B", "-I", str(ws / "analysis" / "cli.py"), "--real"],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode != 0
    out = json.loads(proc.stdout)
    assert out["status"] == "manifest_failed"
    assert any("SHA-256" in r or "摘要" in r for r in out["reasons"])
    assert "main" not in out


def test_real_branch_stops_on_schema_key_mismatch(tmp_path: Path):
    # 审查报告 #3：清单字节数与摘要均匹配，但文件键名与 input_schema.json 不符，
    # 在结构核对阶段立即停止并写失败状态，不做任何计算。
    ws = _build_synthetic_real_workspace(tmp_path)
    g_path = ws / "data" / "grades" / "train.jsonl"
    bad_lines = []
    for line in g_path.read_text(encoding="utf8").splitlines():
        obj = json.loads(line)
        obj["wrong_score_key"] = obj.pop("score")
        bad_lines.append(json.dumps(obj) + "\n")
    bad_bytes = "".join(bad_lines).encode("utf8")
    g_path.write_bytes(bad_bytes)

    # 更新清单使清单校验通过，专门测试结构核对拦截
    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    manifest["files"]["psych_grades"]["bytes"] = len(bad_bytes)
    manifest["files"]["psych_grades"]["sha256"] = _sha256_bytes(bad_bytes)
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    proc = subprocess.run(
        [sys.executable, "-B", "-I", str(ws / "analysis" / "cli.py"), "--real"],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode != 0
    out = json.loads(proc.stdout)
    assert out["status"] == "schema_failed"
    assert any("score" in r for r in out["reasons"])
    assert "main" not in out


def test_fix2_1_run_real_branch_enforces_gate_directly(tmp_path: Path):
    # 返工2 #1（review2 第五节 HIGH·B）：
    # 两份放行记录均不存在时直接调用 real_io.run_real_branch，必须在入口第一步返回门禁拒绝，不读任何输入。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    (ws / "SEAL_RECORD.json").unlink()
    (ws / "AUTHOR_RELEASE.json").unlink()
    assert gate.check_gate(ws)["allowed"] is False

    probe = f"""
import os, sys
from pathlib import Path
ws = Path({str(ws)!r}).resolve()
sys.path.insert(0, str(ws / "analysis"))
import real_io

opened_ws_files = []
def hook(event, args):
    if event == "open" and args and not isinstance(args[0], int):
        try:
            p = Path(os.fsdecode(args[0])).resolve()
            if ws in p.parents:
                opened_ws_files.append(p.relative_to(ws).as_posix())
        except Exception:
            pass

sys.addaudithook(hook)
rc, out = real_io.run_real_branch(ws)
assert rc == 2, f"Expected rc=2, got rc={{rc}}, status={{out.get('status')}}"
assert out.get("status") == "gate_rejected", f"Expected gate_rejected, got {{out}}"
assert out.get("allowed") is False
assert "main" not in out
assert not opened_ws_files, f"Should not open any input/manifest file before gate, opened: {{opened_ws_files}}"
"""
    proc = subprocess.run(
        [sys.executable, "-B", "-I", "-c", probe],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_fix2_2a_schema_check_stops_on_first_source_failure(tmp_path: Path):
    # 返工2 #2（review2 第五节 MEDIUM·B，后半部分）：
    # 主库首行缺 example_tags，随后判定文件含合法合成布尔向量及分数；
    # 首个来源结构失败后应立即停止，不再打开后面的回答表、判定表或压缩包。
    ws = _build_synthetic_real_workspace(tmp_path)
    hb_path = ws / "data" / "raw" / "healthbench_full.jsonl"
    hb_lines = hb_path.read_text(encoding="utf8").splitlines(keepends=True)
    row0 = json.loads(hb_lines[0])
    row0.pop("example_tags")
    hb_lines[0] = json.dumps(row0, ensure_ascii=False) + "\n"
    hb_bytes = "".join(hb_lines).encode("utf8")
    hb_path.write_bytes(hb_bytes)

    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    manifest["files"]["healthbench_full"]["bytes"] = len(hb_bytes)
    manifest["files"]["healthbench_full"]["sha256"] = _sha256_bytes(hb_bytes)
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    probe = f"""
import os, sys
from pathlib import Path
ws = Path({str(ws)!r}).resolve()
sys.path.insert(0, str(ws / "analysis"))
import real_io

later_targets = {{
    (ws / "data" / "responses" / "train.jsonl").resolve(),
    (ws / "data" / "grades" / "train.jsonl").resolve(),
    (ws / "data" / "raw" / "hbp_assets.zip").resolve(),
}}
tracking = False
opened_after_manifest = []
orig_verify_manifest = real_io.verify_input_manifest
def wrapped_verify_manifest(*a, **kw):
    global tracking
    res = orig_verify_manifest(*a, **kw)
    tracking = True
    return res
real_io.verify_input_manifest = wrapped_verify_manifest

def hook(event, args):
    if tracking and event == "open" and args and not isinstance(args[0], int):
        try:
            p = Path(os.fsdecode(args[0])).resolve()
            if p in later_targets:
                opened_after_manifest.append(p.relative_to(ws).as_posix())
        except Exception:
            pass

sys.addaudithook(hook)
rc, out = real_io.run_real_branch(ws)
assert rc == 1
assert out["status"] == "schema_failed"
assert any("example_tags" in r for r in out["reasons"])
assert "main" not in out
assert not opened_after_manifest, f"Should stop on first failed source, but opened: {{opened_after_manifest}}"
"""
    proc = subprocess.run(
        [sys.executable, "-B", "-I", "-c", probe],
        capture_output=True,
        text=True,
        encoding="utf8",
        env=_subproc_env(tmp_path),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_fix2_2b_schema_check_does_not_decode_grade_values(tmp_path: Path, monkeypatch):
    # 返工2 #2（review2 第五节 MEDIUM·B，前半部分）：
    # 结构核对只读键名和值类型，不得调用 json.loads 把判定布尔向量和分数解码成 Python 值保留。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    manifest = json.loads((ws / "INPUT_MANIFEST.sha256").read_text(encoding="utf8"))
    schema = json.loads((ws / "analysis" / "input_schema.json").read_text(encoding="utf8"))

    def forbid_json_loads(*_a, **_kw):
        raise AssertionError("verify_input_schemas 不得调用 json.loads 解码业务值")

    monkeypatch.setattr(real_io.json, "loads", forbid_json_loads)
    rep = real_io.verify_input_schemas(ws, manifest, schema)
    assert rep.ok, rep.reasons

    # 进一步验证结构解析器对不同布尔判定与不同浮点分数完全擦除具体值（只保留类型标签）
    s1 = real_io._parse_json_structure(
        '{"prompt_id": "a", "model": "m", "judge": "J1", "criteria_met": [true, true], "score": 0.8}'
    )
    s2 = real_io._parse_json_structure(
        '{"prompt_id": "b", "model": "n", "judge": "J2", "criteria_met": [false, true, false], "score": 0.1}'
    )
    assert s1 == s2


def test_fix2_3_roster_610_dialogs_rejected(tmp_path: Path):
    # 返工2 #3（review2 第五节 HIGH·A）：
    # 冻结名册误用 610 段，回答表（17,080 行）和判定表（51,240 行）与它内部一致，模型和裁判数正确；
    # 固定版本要求 611 段，必须在分析前返回 validation_failed，不得产出 main。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path, n_psych_dialogs=610)
    rc, out = real_io.run_real_branch(ws)
    assert rc == 1, f"Expected rc=1, got rc={rc}, status={out.get('status')}"
    assert out["status"] == "validation_failed", f"Expected validation_failed, got {out['status']}"
    assert out["validation"]["ok"] is False
    assert any("611" in r for r in out["validation"]["reasons"])
    assert "main" not in out


def test_fix2_4_non_integer_points_rejected_without_truncation(tmp_path: Path):
    # 返工2 #4（review2 第五节 HIGH·A）：
    # 前 5 行符合结构，第 6 行主库某点值为 JSON 数字 -4.9（映射要求 int），或布尔/字符串；
    # 必须拒绝该行并返回失败状态，绝不 int() 截断成 -4。
    import pipeline as pl
    import real_io

    for bad_pts in (-4.9, True, "-4"):
        sub = tmp_path / f"case_{type(bad_pts).__name__}"
        ws = _build_synthetic_real_workspace(sub)
        hb_path = ws / "data" / "raw" / "healthbench_full.jsonl"
        hb_lines = hb_path.read_text(encoding="utf8").splitlines(keepends=True)
        row5 = json.loads(hb_lines[5])  # 第 6 行（0-based index 5）
        target_did = row5["prompt_id"]
        row5["rubrics"] = [
            {"criterion": "pos1", "points": 10, "tags": ["axis:accuracy"]},
            {"criterion": "neg1", "points": bad_pts, "tags": ["axis:safety"]},
        ]
        hb_lines[5] = json.dumps(row5, ensure_ascii=False) + "\n"
        hb_bytes = "".join(hb_lines).encode("utf8")
        hb_path.write_bytes(hb_bytes)

        # 将该段在判定表中的命中全设为只中正项（score=1.0），排除因分数不复现被拒，纯测点值类型拦截
        g_path = ws / "data" / "grades" / "train.jsonl"
        g_lines = []
        prefix = f'{{"prompt_id": "{target_did}", '
        for gl in g_path.read_text(encoding="utf8").splitlines(keepends=True):
            if gl.startswith(prefix):
                gobj = json.loads(gl)
                gobj["criteria_met"] = [True, False]
                gobj["score"] = 1.0
                g_lines.append(json.dumps(gobj) + "\n")
            else:
                g_lines.append(gl)
        g_bytes = "".join(g_lines).encode("utf8")
        g_path.write_bytes(g_bytes)

        m_path = ws / "INPUT_MANIFEST.sha256"
        manifest = json.loads(m_path.read_text(encoding="utf8"))
        manifest["files"]["healthbench_full"]["bytes"] = len(hb_bytes)
        manifest["files"]["healthbench_full"]["sha256"] = _sha256_bytes(hb_bytes)
        manifest["files"]["psych_grades"]["bytes"] = len(g_bytes)
        manifest["files"]["psych_grades"]["sha256"] = _sha256_bytes(g_bytes)
        m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
        _reseal_workspace(ws)

        rc, out = real_io.run_real_branch(ws)
        assert rc == 1, f"bad_pts={bad_pts!r} was accepted: status={out.get('status')}"
        assert out["status"] in ("schema_failed", "validation_failed")
        assert "main" not in out
        assert "q2" not in out

        # 同时验证内存记录装配入口 assemble_from_records 亦拒绝非整数点值，绝不截断
        assembled = pl.assemble_from_records(
            [{"prompt_id": "syn_d0", "rubrics": [{"points": 10}, {"points": bad_pts}]}],
            [{"prompt_id": "syn_d0", "model": "m0"}],
            [
                {"prompt_id": "syn_d0", "model": "m0", "judge": "J1", "criteria_met": [True, False], "score": 1.0},
                {"prompt_id": "syn_d0", "model": "m0", "judge": "J2", "criteria_met": [True, False], "score": 1.0},
                {"prompt_id": "syn_d0", "model": "m0", "judge": "J3", "criteria_met": [True, False], "score": 1.0},
            ],
            expected_dialogs=frozenset(["syn_d0"]),
            expected_models=frozenset(["m0"]),
            expected_judges=("J1", "J2", "J3"),
        )
        p_out = pl.run_pipeline(
            assembled["input_data"],
            frozenset(),
            expected_dialogs=frozenset(["syn_d0"]),
            expected_models=frozenset(["m0"]),
            expected_judges=("J1", "J2", "J3"),
            published_scores=assembled["published_scores"],
            synthetic=True,
        )
        assert p_out["status"] == "validation_failed"
        assert "main" not in p_out


def test_fix2_5a_row6_missing_key_returns_schema_failed_no_keyerror(tmp_path: Path):
    # 返工2 #5（review2 第五节 MEDIUM·C，触发 1）：
    # 判定表前 5 行正常，第 6 行缺 score，清单与文件一致；应返回带原因的 schema_failed，不抛 KeyError。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    g_path = ws / "data" / "grades" / "train.jsonl"
    g_lines = g_path.read_text(encoding="utf8").splitlines(keepends=True)
    row5 = json.loads(g_lines[5])
    row5.pop("score")
    g_lines[5] = json.dumps(row5) + "\n"
    g_bytes = "".join(g_lines).encode("utf8")
    g_path.write_bytes(g_bytes)

    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    manifest["files"]["psych_grades"]["bytes"] = len(g_bytes)
    manifest["files"]["psych_grades"]["sha256"] = _sha256_bytes(g_bytes)
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    rc, out = real_io.run_real_branch(ws)
    assert rc == 1
    assert out["status"] == "schema_failed"
    assert any("score" in r for r in out["reasons"])
    assert "main" not in out


def test_fix2_5b_manifest_missing_path_returns_manifest_failed_no_keyerror(tmp_path: Path):
    # 返工2 #5（review2 第五节 MEDIUM·C，触发 2）：
    # 清单 pilot_ids 条目漏写 path；应返回带原因的 manifest_failed，不抛 KeyError: 'path'。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    del manifest["files"]["pilot_ids"]["path"]
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    rc, out = real_io.run_real_branch(ws)
    assert rc == 1
    assert out["status"] == "manifest_failed"
    assert any("pilot_ids" in r for r in out["reasons"])
    assert "main" not in out


def test_fix2_6a_manifest_requires_zip_member_fields_and_intersection(tmp_path: Path):
    # 返工2 #6（review2 第五节 MEDIUM·A，触发 1）：
    # 清单遗漏 ZIP 成员名、成员字节数、成员 SHA-256 和冻结的四段交集，必须失败，不得返回 ok。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    for k in ("member", "member_bytes", "member_sha256"):
        manifest["files"]["hbp_zip"].pop(k, None)
    manifest["rosters"].pop("pilot_psych_intersection", None)
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    rc, out = real_io.run_real_branch(ws)
    assert rc == 1, f"Expected failure when zip member & intersection omitted, got {out.get('status')}"
    assert out["status"] == "manifest_failed"
    assert any("hbp_zip" in r for r in out["reasons"])
    assert any("pilot_psych_intersection" in r for r in out["reasons"])
    assert "main" not in out


def test_fix2_6b_manifest_zip_member_must_match_input_schema(tmp_path: Path):
    # 返工2 #6（review2 第五节 MEDIUM·A，触发 2）：
    # 令清单成员为 alternate.jsonl，与 input_schema.json 指定的成员不同，ZIP 中只有前者且全部哈希匹配；
    # 必须因两处成员声明不一致而失败，不得择一采用清单成员。
    import real_io

    ws = _build_synthetic_real_workspace(tmp_path)
    alt_rows = [
        {
            "prompt_id": "syn_alt_1",
            "use_case": "other",
            "rubrics": [
                {"criterion_text": "good", "points": 10},
                {"criterion_text": "bad", "points": -5},
            ],
        }
    ]
    alt_bytes = "".join(json.dumps(r) + "\n" for r in alt_rows).encode("utf8")
    zip_path = ws / "data" / "raw" / "hbp_assets.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("alternate.jsonl", alt_bytes)
    zip_raw = zip_path.read_bytes()

    m_path = ws / "INPUT_MANIFEST.sha256"
    manifest = json.loads(m_path.read_text(encoding="utf8"))
    manifest["files"]["hbp_zip"] = {
        "path": "data/raw/hbp_assets.zip",
        "bytes": len(zip_raw),
        "sha256": _sha256_bytes(zip_raw),
        "member": "alternate.jsonl",
        "member_bytes": len(alt_bytes),
        "member_sha256": _sha256_bytes(alt_bytes),
    }
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf8")
    _reseal_workspace(ws)

    rc, out = real_io.run_real_branch(ws)
    assert rc == 1, f"Expected failure on member mismatch, got {out.get('status')}"
    assert out["status"] == "schema_failed"
    assert any("alternate.jsonl" in r and "healthbench_professional_eval.jsonl" in r for r in out["reasons"])
    assert "main" not in out
    assert "q2" not in out

