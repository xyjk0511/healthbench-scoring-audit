# 封存环境（合成检验所用）

按 PREREG §3.6，语料内重抽稳定区间依赖 NumPy 版本，故登记实际运行环境。

| 项 | 版本 |
|---|---|
| Python | 3.12.10（MSC v.1943 64 bit (AMD64)） |
| NumPy | 2.3.5 |
| SciPy | 1.17.1（已不再用于 τ-b 计算） |
| pytest | 9.1.1 |
| OS | Windows（PowerShell，隔离副本 D:/agy-iso/p10c-code） |

- 重抽：`np.random.Generator(np.random.PCG64(20261124))`，
  `rng.integers(0, C, size=(2000, C), dtype=np.int64)`；2,000 个比例用 `Fraction` 保存并按精确线性插值取 2.5% / 97.5% 分位数。
- Kendall τ-b：由 `fractions.Fraction` 精确模型对计数直接按 `(C - D) / sqrt((n0 - n1)(n0 - n2))` 计算；分母为 0 时直接记 `NA：排序相关未定义`。
- 精确算术：标准库 `fractions.Fraction`（§3.4–§3.7、§4 边界比较、§5 Q2 分位数、§6 Q3 同分判定、均值与排名）。
- 除 Python 标准库与 NumPy 外核心管线无其他第三方运行时依赖；pytest 仅用于合成检验。
