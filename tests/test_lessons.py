"""经验库写入前过滤废话规则。"""
from src.harness.lessons import Lesson, LessonStore


def test_bad_network_or_manual_rule_is_rejected(tmp_path):
    store = LessonStore(tmp_path / "lessons.md")
    assert store.append(Lesson("tool_error", "x", "下次先确认网络与 Key 再开工")) is False
    assert store.append(Lesson("tool_error", "x", "人工介入修这个错")) is False
    assert "确认网络" not in (tmp_path / "lessons.md").read_text(encoding="utf-8")


def test_specific_rule_is_kept(tmp_path):
    store = LessonStore(tmp_path / "lessons.md")
    rule = "历史消息 tool_calls 配对不合法时，先修配对再重试"
    assert store.append(Lesson("tool_error", "HTTP 400", rule)) is True
    assert rule in (tmp_path / "lessons.md").read_text(encoding="utf-8")


def test_lessons_are_capped_but_human_rules_survive(tmp_path):
    from src.harness.lessons import MAX_LESSONS

    store = LessonStore(tmp_path / "lessons.md")
    human = "必须处理空值"
    store.append(Lesson("tool_error", "人工", human, evidence="人工注入"))
    for i in range(30):
        store.append(Lesson("tool_error", f"条件{i}", f"规则{i}"))
    lessons = store.all()
    assert len(lessons) <= MAX_LESSONS
    assert any(item.rule == human for item in lessons)
