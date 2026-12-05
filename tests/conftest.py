"""把项目根目录加入 sys.path，使测试可以直接 import src.*。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 关掉请求节流：否则每个 mock 的模型调用都要真等几秒，
# 整套测试会从几秒变成几分钟，直接跑不完（第一版就踩过这个坑）。
# 节流本身的逻辑由 tests/test_throttle.py 单独测（那里会手动开）。
from src.core import throttle  # noqa: E402

throttle.disable()
