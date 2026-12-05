"""R58：没有测试时，HTML 产物可冒烟验收；失败断言不能绕过。"""
from types import SimpleNamespace

from src.harness.verification import VerificationMixin


class _Dummy(VerificationMixin):
    def __init__(self, ok, text):
        self.profile = SimpleNamespace(linter="none", verify_method="commands")
        self.cfg = {"budget": {}, "holes": {}, "tdd": {"enabled": False}}
        self.last_ctx = None
        self._ok = ok
        self._text = text

    def _run_verify_command(self, command, ws):
        return self._ok, self._text


def _task():
    from src.harness.tasks import Task

    return Task("T-1", "做网站", acceptance={"commands": ["python -m pytest -q"]})


def _site(tmp_path, with_js=True):
    (tmp_path / "index.html").write_text("<canvas></canvas><script src='js/a.js'></script>",
                                         encoding="utf-8")
    if with_js:
        (tmp_path / "js").mkdir()
        (tmp_path / "js" / "a.js").write_text("x", encoding="utf-8")


def test_no_tests_accepts_html_artifact(tmp_path):
    _site(tmp_path)
    ok, out = _Dummy(False, "no tests ran in 0.01s")._verify(_task(), tmp_path)
    assert ok is True and "[SMOKE]" in out


def test_real_assertion_failure_not_bypassed(tmp_path):
    _site(tmp_path)
    ok, _out = _Dummy(False, "assert False FAILED tests/test_a.py::test_x")._verify(
        _task(), tmp_path)
    assert ok is False


def test_no_tests_without_artifact_fails(tmp_path):
    ok, _out = _Dummy(False, "no tests ran")._verify(_task(), tmp_path)
    assert ok is False
