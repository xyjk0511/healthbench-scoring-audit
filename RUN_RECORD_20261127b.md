# p10c 第二次正式运行记录（封存修订 A 之后）

- 时间：2026-11-27 16:47–16:49 PST。
- 依据：作者 2026-11-27 16:27 PST 原话“p10c 选 A”；修订记录 `work/run-20261127/SEAL_AMENDMENT_20261127.json`；偏离第 6 条见 `RUN_DEVIATIONS_20261127.md`。OSF 登记 4pb6m 不改。
- 第一次正式运行（同日，`work/run-20261127/`）在读主数据之前因 Professional 文件两个顶层键名不符失败，未读 Psych 判定和分数。

## 运行前核对

| 项 | 结果 |
|---|---|
| 验收测试 | 收集 89 项；默认编码 89 passed，`-X utf8` 89 passed；JUnit 用例集合与收集清单相同（`acceptance_rerun.json`） |
| 测试前后代码摘要 | 相同：analysis `0834d9d2e5a7a7dfa755f855b06818611a668e1411b2e22e1af58e4cace2e9d4`，PREREG.md `c5db6a31…`，INPUT_MANIFEST `0e56b690…` |
| 放行 | 新 `AUTHOR_RELEASE.json`（主线程按作者 2026-11-24 授权代签），sha256 表与 `SEAL_RECORD.json` 逐字相同；旧放行另存 `work/run-20261127/AUTHOR_RELEASE_v1_first_run.json` |
| 门禁 | `gate.check_gate(Path('.'))` → `allowed: true, reasons: []` |

## 运行

```
PYTHONDONTWRITEBYTECODE=1 python -X utf8 -B -I analysis/cli.py --real > work/run-20261127b/formal.json 2> work/run-20261127b/formal.stderr.txt
```

退出码 0；stderr 为空；`status: ok`；`validation.ok: true`。输出哈希见 `output_sha256.txt`（formal.json `ad60a84a599210fc4b6b2840a62f683e3847512d2b396d5d4db625966d40020c`）。

## 主要数字（直接读自 formal.json）

| 项 | 值 |
|---|---|
| 总体 | 611 段对话，排除试点 4 段，无负分条目 37 段，最终 570 段；回答单元 15,960 |
| 负对照 | 37 段无负分对话、1,036 个回答单元，多数判定事件 0，单评审 [0,0,0]，通过 |
| N（负分命中）回答 | 8,389；贡献对话 525 段（门槛 200 与 30 均满足） |
| θ（N 中不低于本模型中位分的比例） | 2975/8389 = 35.46% |
| 语料内重抽区间 | 有效 2,000 次、无效 0；L = 33.68%，U = 37.38% |
| 判定 | 第 5 步：“语料内重抽稳定区间整体高于 20%” |
| 含试点的敏感性分析 | θ = 2992/8448 = 35.42% |

按 PREREG 第 72、105 行：先报原语料 θ 及分子分母，再报区间分类；θ 是这份固定语料和这套判定程序下的共现比例，不说明负分扣分降低了某个回答的分数，也不是对心理健康对话总体的推断。

## 待办

- Astra 从原始输入独立重算总体、负对照、θ 分子分母（可行时含重抽区间）。
- 稿件结果节。

## 独立重算（2026-11-27 16:58 PST，Astra，只读，未读 `analysis/` 实现代码）

48 项比对 0 项不一致：输入哈希、阴性对照、总体各步、θ 分子分母、贡献对话、`p_NH`、`p_H_given_notN`、三个分值段、含试点敏感性 θ、重抽 L/U 与判定全部相同。报告与脚本存 `verification/astra-20261127b/`。
Astra 指出两处预注册文字的歧义（都不改变判定）：① 含试点敏感性分析是否重算各模型中位数（重算得 2992/8448，正式代码按此；不重算得 2986/8448）；② 区间“线性插值”未指明分位位置公式（NumPy 默认 linear 精确复现正式端点，hazen、weibull 端点差约 0.0001，判定不变）。稿件方法节应写明这两处所用的读法。
