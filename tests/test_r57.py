"""R57：环境探针测试不能冒充作品验收。"""
from types import SimpleNamespace

from src.harness.verification import VerificationMixin


class _Dummy(VerificationMixin):
    def __init__(self):
        self.profile = SimpleNamespace(linter="none", verify_method="commands")
        self.cfg = {"budget": {}, "holes": {}, "tdd": {"enabled": False}}
        self.last_ctx = None

    def _run_verify_command(self, command, ws):
        return True, "1 passed"


def _task():
    from src.harness.tasks import Task

    return Task("T-1", "做网站", acceptance={"commands": ["python -m pytest -q"]})


def test_environment_probe_is_not_acceptance(tmp_path):
    (tmp_path / "index.html").write_text("<canvas></canvas>", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_env_probe.py").write_text(
        "import shutil\n\ndef test_probe():\n    assert shutil.which('node') is not None\n",
        encoding="utf-8")
    ok, out = _Dummy()._verify(_task(), tmp_path)
    assert ok is False and "环境探针" in out


def test_real_assertion_passes_quality_gate(tmp_path):
    (tmp_path / "index.html").write_text("<canvas></canvas>", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_page.py").write_text(
        "from pathlib import Path\n\ndef test_page():\n    assert Path('index.html').is_file()\n",
        encoding="utf-8")
    ok, _out = _Dummy()._verify(_task(), tmp_path)
    assert ok is True
