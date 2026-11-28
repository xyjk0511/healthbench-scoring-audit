# 登记后、首次正式运行前的运行说明与偏离记录（p10c，2026-11-27）

- **封存版本**：第 4 版预注册，`SEAL_RECORD.json` 记 2026-11-26 17:46:57 PST 冻结；正文 `PREREG.md` SHA-256 `c5db6a31f49a8e7729013008e39a756184b12ddc0b181cc8b3aa4674a65a9cf5`，代码树 `analysis` 摘要 `2e60a4962c20a3ca74362e2b9e356e59e9ca0f2293963da470432efe97ad83fa`，输入清单 `INPUT_MANIFEST.sha256` 摘要 `0e56b690a84873b828703fb1ffc333bf55104929ab1797f111e25a51eec61f63`。三项均未改动。
- **OSF 登记**：`4pb6m`，保密至 2030-11-24。
- **本说明写于**：封存与登记之后、任何真实数据正式运行之前。截至写作时，没有在 HealthBench-Psych 真实判定上计算 θ、#(N)、任何模型的 m_k、Q2、Q3 或其近似量。
- **登记后深审**：Astra 只读深审加全尺寸合成全链演练（报告 `D:/论文/work/directions/17-round5/next-phase/dr_p10c.report.md`）。封存代码在合成输入上走通全链，已知答案全部吻合；正式链网络与模型 API 调用为 0。报告列出 2 条 HIGH、2 条 MEDIUM、1 条 LOW，下文逐条处理。
- **不改封存代码**：门禁 `analysis/gate.py` 要求封存记录与放行记录的 `sha256` 表逐字相同，并与磁盘实测一致。下列各条都不需要改代码，因此本次运行使用的就是封存代码本身。

| 编号 | 深审问题 | 处理 | 对结果的可能影响 |
|---|---|---|---|
| 1 | （HIGH·C）代码副本目录 `D:/agy-iso/p10c-code` 是第 3.1 版草稿，与封存不符。 | 正式运行只在项目目录 `D:/论文/work/directions/28-healthbench-scoring-audit` 执行。该目录 34 个登记文件逐个与封存记录相符（深审核对 34/34）。 | 无。 |
| 2 | （HIGH·B）逐行分数复算失败时，失败原因原文含重算分和发布分。预注册 §4 第 1 条：验收失败只报告失败状态。 | 运行时标准输出和标准错误都重定向到 `work/run-20261127/` 下的文件，不在终端显示。先算文件 SHA-256 并记时间，再用 `work/run-prep/peek_failure.py` 读出状态、原因条数和原因类别，不读数值。只有 `status` 为成功、验收通过且阴性对照通过时才打开完整输出。 | 无；只约束运行者看到什么。 |
| 3 | （MEDIUM·B）预注册 §3.1 第 4 项写“与发布的未校正 `score` 完全相等”，代码 `pipeline.py` 的 `_score_matches_published` 先比较官方同序浮点复算值是否与发布值相等，不等时再接受与精确有理数相差不超过 `1e-12` 的发布值。 | 沿用封存代码。依据：该做法在封存时已写进代码目录的技术说明 `analysis/SPEC_QUESTIONS.md` 第 10 项（该文件 SHA-256 `2036e989…dfc5b` 登记于 `SEAL_RECORD.json` 的 `analysis_file_sha256`，早于封存），理由是发布值为 JSON 浮点，`0.3333333333333333` 这类值与精确分数不可能逐位相等。本说明把“完全相等”读作“与官方浮点算法逐位相等，或与精确值相差在浮点表示误差内”。 | 本次运行无法得知是否有行只在容差内通过（封存代码不单独计数）。分母是正分点值之和；两个分母都不超过 D 的不同分数相差至少 1/D²，只要 D < 10⁵，这个差就大于 1e-10，远大于容差 `1e-12`，所以容差不会把两个不同的分数判为相等（真实细则的点值之和本次未读取，不对其上限作断言）。 |
| 4 | （MEDIUM·C）封存模板 `results_main.csv` 要求逐模型三个负分点值档的 N 数和 N 且 H 数（6 列），封存代码只产出跨模型合计（`main.point_bins`）。 | 预注册 §3.7 第 89 行只要求“按命中负分点值档分列”，未要求逐模型。报告照封存代码给出总体分档；模板中 6 个逐模型分档列填“未产出：封存代码不计算，见 RUN_DEVIATIONS 第 4 条”，不填 NA（预注册第 90 行的 NA 专指分母为 0），也不用合计代替。 | 少报一张逐模型分档的描述表；判据不受影响。 |
| 5 | （LOW·C）Windows 默认编码下输出中文会报 `UnicodeEncodeError`。 | 正式命令固定带 `-X utf8`。 | 无。 |

## 正式运行命令与失败处理

在项目目录执行，环境为封存记录的 Python 3.12.10、NumPy 2.3.5：

```
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -B -I analysis/cli.py --real > work/run-20261127/formal.json 2> work/run-20261127/formal.stderr.txt
```

- 退出码 2 且状态为 `gate_rejected`：门禁拒绝，尚未读取数据。允许改正放行记录后重试，每次重试记入运行记录。
- 其他任何非零退出、`status` 非成功、验收失败、阴性对照不为 0 或进程崩溃：按预注册 §4 第 1 条，失败本身就是登记结果。不打开完整输出，不改规则，不重跑，停下报告作者。
- 结果表由 `work/run-prep/fill_tables.py` 从正式 JSON 原样生成。该脚本在看任何真实结果前写好，并已用合成输出测试。

## 放行前核对

- 放行记录 `AUTHOR_RELEASE.json` 的 `sha256` 表与 `SEAL_RECORD.json` 逐字相同；本说明、填表脚本和验收记录的哈希写在表外字段。
- 签放行前、跑完 89 项测试后，各重算一次 `analysis` 代码树摘要，确认测试没有改动受控文件。
- 放行由主线程按作者 2026-11-24 授权代签（`SEAL_RECORD.json` 的 `author_confirmations` 写明作者可在首次正式运行前撤回）。

## 运行前补记的脚本哈希

以下三个脚本由 swe-2 编写，主线程 2026-11-27 05:2x PST 复跑测试（6 passed）并审读 `peek_failure.py` 后登记，早于正式运行：

- `work/run-prep/fill_tables.py`：`b76609228c725f674d9d8583cd91771de32a62359e13758cf22832e0f05ea1f8`
- `work/run-prep/peek_failure.py`：`81944c5ce687016bdf20de8e1634284c10f402fc5278c9903a0cb570176a22b7`
- `work/run-prep/test_fill_tables.py`：`33db291baf778c103e72c7371070464c4a1c209aeb91eb6bf5f5ba1ff4b415c5`
- 验收记录 `work/run-20261127/acceptance_20261127.json`：`3694dfb8a863f412e7496e6db03ea886aa0e8b4cf9b7ca6a529d4736e252f93b`

| 6 | （事后登记）封存 `input_schema.json` 对 HealthBench Professional 假定的两个顶层键名与实际不符：假定 `prompt_id`/`rubrics`，实际 `id`/`rubric_items`；细则子键 `criterion_text`、`points` 与 `use_case` 与假定一致。 | 作者 2026-11-27 16:27 PST 决定选 A：登记偏离，只改 `analysis/input_schema.json` 第 38、40 行两个 `key`（`prompt_id`→`id`、`rubrics`→`rubric_items`）；`parent` 按决定单保持逻辑名 `rubrics` 不变，其余任何字段、规则、阈值、文件未动。原 `SEAL_RECORD.json` 已原样另存为 `SEAL_RECORD_v4_as_registered.json`，新表 `sha256.analysis` 与 `analysis_file_sha256[analysis/input_schema.json]` 更新为新摘要，并加 `amendment` 字段指向 `work/run-20261127/SEAL_AMENDMENT_20261127.json`（含旧/新摘要、diff、首次失败输出 SHA-256、作者确认原话）。 | 首次正式运行在读主数据前即失败：退出码 1、`status: schema_failed`、原因为“结构核对缺键 (hbp_professional 第 1 行)”；HealthBench-Psych 判定和分数未被读取或输出，无任何实测结果受影响。改动只涉及 §5 Q2 次要数据集的字段映射，不改判定、合并、分层、判界规则。测试 `analysis/tests/test_cli_and_real.py` 的合成 Professional 夹具原样沿用了同一对旧键名，同一次修订把第 284、286、292、294 行改为 `id`/`rubric_items`（Psych 夹具和所有断言未动）；修订后 89 项测试两种编码全部通过，`analysis` 代码摘要为 `0834d9d2…`。OSF 登记 `4pb6m` 不改，本次失败与修订在论文与 OSF 附加材料中披露。 |
