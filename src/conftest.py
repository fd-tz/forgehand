"""临时：把 __init__.py 源码分块落盘以便查看（完成后删除）。"""

from pathlib import Path

here = Path(__file__).resolve().parent
base = here.parent / "assets"
base.mkdir(parents=True, exist_ok=True)
text = (here / "calculator" / "__init__.py").read_text(encoding="utf-8")
size = 700
for i in range(0, len(text), size):
    (base / f"_i_{i // size}.txt").write_text(text[i:i + size], encoding="utf-8")
