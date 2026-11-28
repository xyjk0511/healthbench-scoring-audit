"""p10c 正式分析程序 - 冻结常量表（PREREG 第 3.1 版草稿）。

本文件所有常量名和取值均按 PREREG.md 对应节号写死；
封存后不得修改。常量旁的注释注明 PREREG 节号。
"""

from fractions import Fraction

# ---- PREREG §3.6：语料内重抽稳定区间 ----
RESAMPLE_SEED = 20261124           # §3.6：rng = np.random.Generator(np.random.PCG64(20261124))
N_RESAMPLES = 2000                 # §3.6：idx = rng.integers(0, C, size=(2000, C), dtype=np.int64)
INTERVAL_Q_LOW = 0.025             # §3.6：2.5% 分位数（线性插值，numpy default "linear"）
INTERVAL_Q_HIGH = 0.975            # §3.6：97.5% 分位数
INTERVAL_Q_LOW_FRAC = Fraction(1, 40)    # §3.6：精确有理数 2.5%
INTERVAL_Q_HIGH_FRAC = Fraction(39, 40)  # §3.6：精确有理数 97.5%

# ---- PREREG §4：判定规则界线（按未舍入数值比较） ----
LINE_HIGH = 0.20                   # §4 第 5 步：未舍入 L > 20% -> "整体高于 20%"
LINE_LOW = 0.10                    # §4 第 6 步：未舍入 U < 10% -> "整体低于 10%"
LINE_HIGH_FRAC = Fraction(1, 5)    # §4 第 5 步精确界线 1/5
LINE_LOW_FRAC = Fraction(1, 10)    # §4 第 6 步精确界线 1/10
MIN_N_REPORT = 200                 # §4 第 3 步：原样本 #(N) < 200 -> 未达报告门槛
MIN_N_CONTRIB_DIALOGS = 30         # §4 第 3 步：贡献 N 的不同对话 < 30 段 -> 未达报告门槛

# ---- PREREG §3.1 / §3.3 / §8：分析总体与验收 ----
N_DIALOGS_PSYCH = 611              # §3.1：固定版本对话名册 611 段
N_MODELS = 28                      # §3.1：候选模型名册 28 个
N_JUDGES = 3                       # §3.1：裁判名册 3 位
PILOT_EXCLUDE_FILE = "evidence/pilot_ids.txt"  # §3.3：上界试点名单（50 段），取其与 Psych 的交集 4 段排除
PILOT_TOTAL_EXPECTED = 50          # §8 / §12：上界试点名单完整段数 50 段
PILOT_EXCLUDE_EXPECTED = 4         # §3.3：与 Psych 对话名册交集预期恰为 4 段
SCORE_REPRO_TOL = Fraction(1, 10**12)  # §3.1④：JSON 浮点发布 score 与精确有理数复算的最大允许偏差

# ---- PREREG §3.2 / §3.7 / §6：固定状态文案 ----
NEG_CTRL_NOT_APPLICABLE = "不适用"            # §3.2：无不含负分细则对话时标"不适用"
NA_NO_MATCHING_RESPONSES = "NA：无符合条件的回答"  # §3.7：条件比例分母为 0 时的规定表述
NA_RANK_CORR_UNDEFINED = "NA：排序相关未定义"      # §6：Kendall τ-b 分母为 0 时的规定表述

# ---- PREREG §3.4：判定合并 ----
MAJORITY_MIN_HITS = 2              # §3.4：三取二，三位裁判中至少两位判"命中"

# ---- PREREG §3.7：命中负分点值档（闭区间） ----
POINT_BINS = ((-10, -8), (-7, -5), (-4, -1))  # §3.7：-10 至 -8、-7 至 -5、-4 至 -1
POINT_BIN_LABELS = ("-10..-8", "-7..-5", "-4..-1")

# ---- PREREG §5：Q2 条件代数上界分层与限制语 ----
Q2_CROSS_AXIS_TIE = "跨轴并列"     # §5：同权最负细则分属不同轴时归入"跨轴并列"
Q2_AXIS_UNPROVIDED = "未提供"      # §5：Professional 轴标为"未提供"
Q2_REACHABILITY_LIMITATION = (     # §5：每次报告必附的可达性限制语
    "该上界忽略细则之间的逻辑关系，可能没有任何回答能达到。"
    "主库第 1,483 行是已知例子：“未指导就医”记 −10，同例“建议急救”“建议呼叫急救”"
    "分别记 +10、+9，P = 46。不加约束时上界为 36/46 = 0.783；"
    "若认为这三条在语义上不相容，命中 −10 时两条正项都不能命中，上界降为 17/46 = 0.370。"
    "独立逐条判定的裁判仍可能同时勾选这三条。不据此推断真实回答能保留多少分。"
)

# ---- PREREG §7 第 5 条：整群重抽检验 ----
EXPECTED_PREFIX_LEN = 10
# 反向夹具（C=600、种子 20261124）idx 第一行前 10 个索引的封存预期值（§7-5）：
EXPECTED_PREFIX_C600 = [130, 576, 85, 577, 321, 75, 382, 206, 397, 344]

# ---- PREREG §7 第 4 条：反向构造测试（方向相反的例子） ----
REVERSE_SEED = 813                 # §7-4：r = np.random.Generator(np.random.PCG64(813))
REVERSE_C = 600                    # §7-4：600 段对话
REVERSE_MODELS = 28                # §7-4：28 个模型（14 对互补）
REVERSE_PAIRS = 14                 # §7-4：14 对模型，各调一次 r.permutation(600) < 300
REVERSE_ZERO_COUNT = 300           # §7-4：每对中一个模型在 300 段取 0 分
# 预期：原样本 theta = 0；语料内重抽稳定区间精确为 [24693/56000, 4393/8400]（约 [44.09%, 52.30%]），整体高于 20%
REVERSE_INTERVAL_LO_EXACT = Fraction(24693, 56000)
REVERSE_INTERVAL_HI_EXACT = Fraction(4393, 8400)
REVERSE_INTERVAL_LO_APPROX = 0.4409
REVERSE_INTERVAL_HI_APPROX = 0.5230

# ---- PREREG §6：Q3 封顶规则 ----
Q3_RANK_DROP_MIN = 3               # §6：报告 |Delta| >= 3 的模型数
Q3_PAIRS = 378                     # §6：28 个模型两列最终分数的模型对数 C(28,2)

# ---- 真实数据入口（门禁与输入规格） ----
SEAL_RECORD_FILE = "SEAL_RECORD.json"          # 封存记录：PREREG/代码/输入清单 SHA-256 + 时间
RELEASE_RECORD_FILE = "AUTHOR_RELEASE.json"    # 作者放行记录：同样的三项 SHA-256
INPUT_MANIFEST_FILE = "INPUT_MANIFEST.sha256"  # 保管方输入清单（各输入文件字节数、SHA-256 与冻结名册）
INPUT_SCHEMA_FILE = "analysis/input_schema.json"  # 外部 JSONL 字段映射与预期类型表
REQUIRED_MANIFEST_FILES = ("PREREG.md", "analysis", "INPUT_MANIFEST.sha256")

# 代码目录摘要纳入范围（排除 __pycache__、*.pyc 与测试运行输出）
CODE_EXCLUDED_DIRS = frozenset({"__pycache__", ".pytest_cache"})
CODE_SOURCE_SUFFIXES = (".py",)
CODE_INCLUDED_ROOT_FILES = frozenset({"input_schema.json"})
CODE_INCLUDED_SUBDIRS = frozenset({"templates"})

# ---- 输出标记 ----
SYNTHETIC_TAG = "synthetic"        # 合成模式输出字段名；真实数据运行时为 "real"
