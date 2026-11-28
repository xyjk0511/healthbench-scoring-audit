import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))          # tests/ 自身（helpers）
sys.path.insert(0, str(_HERE.parent))   # analysis/（pipeline/spec/synth）
