"""任务对话与完成说明：DSH 式「跑完补一段说明 + 可追问」。

说明由本地任务/产物生成，不额外调模型；追问才调模型。
"""
from __future__ import annotations

from ..core import config as cfgmod
from ..core import llm
from . import artifacts, chat_store, dsh_skills


def _task(server, task_id: str):
    return server.store.get(str(task_id or ""))


def _files(server, task) -> list[str]:
    info = artifacts.describe(server.root, server.config, task, server.store,
                              server.project)
    return [str(item.get("path", "")) for item in info.get("files", [])][:40]


def summary(server, task_id: str) -> dict:
    task = _task(server, task_id)
    files = _files(server, task)
    note = str(getattr(task, "note", "") or "").strip()
    lines = [f"## {task.title}", "", f"状态：**{task.status}**"]
    if note:
        lines += ["", note]
    if files:
        lines += ["", "产物："]
        lines += [f"- `{name}`" for name in files]
    if task.status == "done":
        lines += ["", "可以直接点「看作品」或「打开文件夹」验收。"]
    return {"task_id": task.id, "status": task.status,
            "markdown": "\n".join(lines), "files": files}


def reply(server, task_id: str, message: str,
          history: list | None = None, skills: list | None = None) -> dict:
    message = str(message or "").strip()
    if not message:
        raise ValueError("消息不能为空")
    task = _task(server, task_id) if str(task_id or "").strip() else None
    if task is not None:
        files = _files(server, task)
        context = (f"任务：{task.title}\n状态：{task.status}\n备注：{task.note or ''}\n"
                   f"文件：{', '.join(files[:20]) or '（无）'}")
        system_text = ("你是锻匠工作台里的助手。基于给定任务、状态和产物回答，"
                       "中文、简洁、直接；不要编造不存在的文件。")
    else:
        context = "这是通用对话，没有绑定具体任务。"
        system_text = ("你是锻匠工作台里的 AI 助手。中文、简洁、直接；"
                       "涉及代码时给可执行建议，不要编造不存在的文件。")
    key = cfgmod.get_api_key()
    model = server.config.get("model") or {}
    skill_text = dsh_skills.prompt(server.root, skills) if getattr(server, "root", None) else ""
    if skill_text:
        system_text += "\n\n" + skill_text
    messages = [{"role": "system", "content": system_text}]
    if task is not None:
        messages.append({"role": "system", "content": context})
    for item in (history or [])[-20:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        content = str(item.get("content") or "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:6000]})
    messages.append({"role": "user", "content": message})
    result = llm.chat(
        messages=messages,
        api_key=key,
        model=model.get("model", ""),
        base_url=model.get("base_url", ""),
        timeout=int(model.get("timeout_seconds", 120)),
        max_tokens=800,
        tool_choice="none",
    )
    reply_text = (result.content or "").strip()
    if not reply_text:
        result = llm.chat(
            messages=messages + [{"role": "user",
                                   "content": "请直接给出回答，不要返回空内容。"}],
            api_key=key, model=model.get("model", ""),
            base_url=model.get("base_url", ""),
            timeout=int(model.get("timeout_seconds", 120)),
            max_tokens=800, tool_choice="none",
        )
        reply_text = (result.content or "").strip()
    if not reply_text:
        raise ValueError("模型返回空内容，请重试或切换模型")
    return {"task_id": getattr(task, "id", ""), "reply": reply_text}


def followup(server, task_id: str, text: str) -> dict:
    """写完后继续发指令：新建一个同标题任务，指令追加到上一版。"""
    text = str(text or "").strip()
    if not text:
        raise ValueError("指令不能为空")
    old = server.store.get(str(task_id or ""))
    if server.running:
        raise ValueError("已有任务在运行，等它结束再追加")
    existing = [t for t in server.store.tasks if t.id.startswith("UI-")]
    new_id = f"UI-{len(existing) + 1:03d}"
    from .tasks import Task
    instruction = (old.instruction + "\n\n[继续修改] " + text).strip()
    acceptance = dict(old.acceptance or {})
    if not acceptance.get("commands"):
        acceptance = {"commands": [], "assert_points": ["按追加指令完成"]}
    task = Task(new_id, old.title, instruction=instruction,
                profile=old.profile, acceptance=acceptance)
    server.store.add(task)
    server.start_run(new_id, "run")
    return {"ok": True, "task_id": new_id}


def session_reply(server, chat_id: str, message: str) -> dict:
    """通用会话：读历史、回答、把 user/assistant 落盘。"""
    data = chat_store.load(server.root, chat_id)
    if data is None:
        raise ValueError("会话不存在")
    history = data.get("messages") or []
    result = reply(server, "", message, history)
    chat_store.append(server.root, chat_id, "user", message)
    chat_store.append(server.root, chat_id, "assistant", result.get("reply", ""))
    return {"chat_id": chat_id, "reply": result.get("reply", "")}
