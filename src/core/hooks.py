"""任务前后 Hook（P4）：用代码在边界上强制检查，而不是靠 prompt 提醒。

只支持工作区根目录 `.harness/hooks/` 下的显式脚本：
    pre_task.py / pre_task.bat / pre_task.sh
    post_task.py / post_task.bat / post_task.sh
脚本由配置启用，模型无法新增或修改它们（.harness 不在工作区写权限内）。
执行环境通过 FORGEHAND_* 环境变量传入，输出合并后回给上层。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from . import sandbox

STAGES = ("pre_task", "post_task")


def _hook_path(root: Path, stage: str) -> Path | None:
    base = Path(root) / ".harness" / "hooks" / stage
    for suffix in (".py", ".bat", ".cmd", ".sh"):
        candidate = base.with_suffix(suffix)
        if candidate.is_file():
            return candidate
    return None


def run(root: Path, stage: str, workspace: Path, task_id: str = "",
        timeout: int = 30) -> tuple[bool, str]:
    """执行一个 Hook；没有脚本视为通过。返回 (ok, 输出)。"""
    if stage not in STAGES:
        raise ValueError(f"未知 Hook 阶段: {stage}")
    script = _hook_path(root, stage)
    if script is None:
        return True, ""

    if script.suffix == ".py":
        command = [sys.executable, str(script)]
    elif script.suffix in (".bat", ".cmd"):
        command = ["cmd", "/c", str(script)]
    else:
        bash = shutil.which("bash")
        if not bash:
            return False, f"{stage} 是 .sh，但当前平台没有 bash"
        command = [bash, str(script)]

    env = {
        "FORGEHAND_STAGE": stage,
        "FORGEHAND_TASK_ID": str(task_id),
        "FORGEHAND_WORKSPACE": str(workspace),
        "FORGEHAND_ROOT": str(root),
    }
    try:
        result = sandbox.run_command(
            command, cwd=workspace, timeout=timeout,
            max_output_chars=4000, env=env,
        )
    except sandbox.SandboxError as exc:
        return False, f"Hook 启动失败: {exc}"
    text = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if result.timeout:
        return False, f"{stage} 超时（{timeout}s）: {text[:800]}"
    return result.returncode == 0, text[:2000]
