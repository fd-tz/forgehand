"""临时探针（用完即删）：打印公共 API 的真实签名。"""

import inspect

from src.calculator import engine, insight, session, themes, voice


def _rows():
    rows = []
    for mod in (themes, voice, insight, session, engine):
        for name, obj in vars(mod).items():
            if callable(obj) and getattr(obj, "__module__", None) == mod.__name__:
                try:
                    sig = str(inspect.signature(obj))
                except (TypeError, ValueError):
                    sig = "(?)"
                rows.append(f"{mod.__name__}.{name}{sig}")
    for target in (themes.paint, themes.get_theme, voice.read_number,
                   insight.analyze, session.Reply.__init__,
                   session.CalculatorSession.__init__):
        try:
            rows.append("---\n" + inspect.getsource(target))
        except (OSError, TypeError):
            rows.append("--- no source")
    return rows


def test_probe():
    assert 0, "\n".join(_rows())
