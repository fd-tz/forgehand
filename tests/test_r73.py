"""R73：审核报告落盘与展示。"""
from src.core.review import ReviewFinding, ReviewResult
from src.harness import review_log
from src.harness.tasks import Task


def test_review_log_roundtrip(tmp_path):
    task = Task("T-1", "做计算器")
    result = ReviewResult(verdict="changes_requested", coverage="partial",
                          findings=[ReviewFinding("a.py", "3", "major", "边界没测")],
                          summary="未审全")
    review_log.write(tmp_path, task, result, "12 passed")
    data = review_log.load(tmp_path, "T-1")
    assert data["verdict"] == "changes_requested"
    assert data["coverage"] == "partial"
    assert data["findings"][0]["file"] == "a.py"
    assert "12 passed" in data["verify_output"]


def test_page_has_review_report():
    from src.harness.webui_page import PAGE
    for anchor in ("reviewModal", "showReview", "/api/review", "审核报告"):
        assert anchor in PAGE, anchor
