"""R72：Planner 未拆出子任务时的多 Agent 兜底。"""
from src.harness.orchestrator import OrchestratorMixin
from src.harness.tasks import Task, TaskStore


class _Fake(OrchestratorMixin):
    def __init__(self, tmp_path):
        self.tasks = TaskStore(tmp_path / "tasks.json")
        self.emitted = []

    def _emit(self, method, *args, **kwargs):
        self.emitted.append((method, args))

    def workspace_for(self, task):
        return self.root


def test_fallback_creates_coder_tester_reviewer(tmp_path):
    fake = _Fake(tmp_path)
    parent = Task("UI-1", "做计算器", profile="code",
                  acceptance={"commands": ["python -m pytest -q"],
                              "assert_points": ["能算 1+1"]})
    fake.tasks.add(parent)
    children = fake._fallback_children(parent, "Planner 空手")
    assert [c.assignee for c in children] == ["Coder", "Tester", "Reviewer"]
    assert children[0].parent == "UI-1"
    assert children[1].depends_on == [children[0].id]
    assert children[2].depends_on == [children[1].id]
    assert "三角色兜底" in parent.note


def test_pipeline_runs_all_three_roles(tmp_path):
    from src.harness.results import RoundResult

    class PipelineFake(_Fake):
        def __init__(self, tmp_path):
            super().__init__(tmp_path)
            self.root = tmp_path
            self.cfg = {"profile": "code"}
            self.roles = []

        def _execute_task(self, task, role_override=None, finalize=True, verify=True):
            role = role_override or task.assignee
            self.roles.append(role)
            if role == "Planner":
                self._fallback_children(task, "mock planner")
            else:
                if task.status == "pending":
                    self.tasks.change_status(task.id, "in_progress")
                self.tasks.change_status(task.id, "done")
            return RoundResult(task.id, True, "ok", 0, 0)

        def _complete_parent(self, parent):
            self.tasks.change_status(parent.id, "done", note="mock complete")

    fake = PipelineFake(tmp_path)
    parent = Task("UI-2", "做计算器", profile="code",
                  acceptance={"commands": ["python -m pytest -q"],
                              "assert_points": ["能算 1+1"]})
    fake.tasks.add(parent)
    fake.run_pipeline("UI-2")
    assert fake.roles[:4] == ["Planner", "Coder", "Tester", "Reviewer"]
    assert fake.tasks.get("UI-2").status == "done"
