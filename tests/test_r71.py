"""R71：动态工作台 + 元宝大项目可读性。"""


def test_page_has_dynamic_dashboard():
    from src.harness.webui_page import PAGE
    for anchor in ("fhSparks", "fhLive", "fhLiveSteps", "initHeroDynamics",
                   "refreshLive", "prefers-reduced-motion", "fhHeroSub"):
        assert anchor in PAGE, anchor
