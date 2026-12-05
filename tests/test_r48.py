"""R48：src 布局的验收/自检命令能 import 到项目包（贪吃蛇回归）。"""
import sys

from src.core import sandbox


def test_src_layout_is_importable_in_commands(tmp_path):
    pkg = tmp_path / "src" / "snake"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "game.py").write_text(
        "INITIAL_LENGTH = 6\nFOOD_SCORE = 20\nclass Snake:\n    body = [0] * 6\n",
        encoding="utf-8")
    result = sandbox.run_command(
        [sys.executable, "-c",
         "from snake.game import INITIAL_LENGTH, FOOD_SCORE, Snake; "
         "print(INITIAL_LENGTH, FOOD_SCORE, len(Snake().body))"],
        cwd=tmp_path, timeout=20)
    assert result.returncode == 0, result.stderr
    assert "6 20 6" in result.stdout


def test_with_pythonpath_prefers_src(tmp_path):
    (tmp_path / "src").mkdir()
    env = sandbox._with_pythonpath(tmp_path, {"X": "1"})
    assert str(tmp_path / "src") in env["PYTHONPATH"]
    assert env["X"] == "1"
