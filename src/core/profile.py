"""TaskProfile —— 场景配置。把"绑死代码场景"的东西抽成可替换的插头。

为什么现在就做这件事：
    核心引擎（Ralph 循环、预算护栏、状态机、外置压缩）是 100% 通用的，
    但目前至少四处把"写代码"这个场景写死了：
      1. system prompt 里写死 "可写路径 src/ 与 tests/"、"不得放宽断言"；
      2. 验收只认 acceptance.commands（跑命令行）；
      3. 内置 lint 只认代码垃圾（del x; x = {}）；
      4. 沙箱只防路径穿越与进程死循环。
    拿去做"写调研报告"，这套 prompt 会让模型非常困惑。

P1 阶段只做**抽取**，不改逻辑：
    硬编码挪到 profile 里，code 场景的行为与现在完全一致。
    P2 再加 ResearchProfile / WritingProfile 和 LLM-as-a-Judge 验收器。

profile 的五个插头：
    prompt_template  这个场景下模型该遵守什么规则
    allowed_tools    能用哪些工具（代码：read_file/run_tests；调研：web_*）
    write_permissions 可写路径前缀（代码：src/；文档：docs/）
    verify_method    怎么验收（代码：pytest；通用：LLM 评分）
    linter           查什么垃圾（代码：ai-lint；文字：重复率）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import runtime

# 场景预设目录：.harness/profiles/
PROFILE_DIR_NAME = ".harness/profiles"
# prompt 模板目录：.harness/prompts/
PROMPT_DIR_NAME = ".harness/prompts"

DEFAULT_PROFILE = "code"


@dataclass
class TaskProfile:
    """一个场景的配置。字段全部有默认值：缺省即代码场景。"""
    name: str = DEFAULT_PROFILE
    # prompt 模板文件名（相对 .harness/prompts/）
    prompt_template: str = "code_agent.md"
    # 该场景可用的工具名；空表示不过滤（用角色裁剪的结果）
    allowed_tools: list[str] = field(default_factory=list)
    # 角色 → 可写路径前缀
    write_permissions: dict[str, list[str]] = field(default_factory=dict)
    # 验收方式：commands（跑命令）| llm_judge（模型评分）
    verify_method: str = "commands"
    # 垃圾检查：ai_lint（代码）| repetition（文字）| none
    linter: str = "ai_lint"

    def write_permission_for(self, role: str) -> list[str]:
        """取某角色的可写前缀。没配就返回空列表 —— 宁可都拒绝也不放开。"""
        return self.write_permissions.get(role, [])

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "prompt_template": self.prompt_template,
                "allowed_tools": self.allowed_tools,
                "write_permissions": self.write_permissions,
                "verify_method": self.verify_method, "linter": self.linter}


# 代码场景：与 P0/P1 现有行为完全一致。写成预设而不是散在代码里，
# 是为了让"换场景"只需加一个同名 json，不用改 Python。
CODE_PROFILE = TaskProfile(
    name="code",
    prompt_template="code_agent.md",
    allowed_tools=[],
    write_permissions={
        # 代码项目可能是 ledgerkit/、backend/、app/ 等任意目录；
        # Coder 不应被锁死在 src/。工具层仍禁止 tests/（Tester 负责）与内部状态。
        "single": ["*"],
        "Planner": [],
        "Coder": ["*"],
        "Tester": ["tests/"],
        "Reviewer": [],
    },
    verify_method="commands",
    linter="ai_lint",
)

BUILTIN_PROFILES: dict[str, TaskProfile] = {"code": CODE_PROFILE}


# ==================== P2：第二个 / 第三个场景 ====================
# 调研与写作共用同一套 Ralph 引擎，只换四个插头：
#   prompt（该场景怎么说）、工具（能做什么）、可写路径、验收方式 + lint。
# 验收统一走 LLM-as-a-Judge（见 judge.py），因为"报告写得好不好"
# 没有 pytest 这种确定性命令可跑。

RESEARCH_PROFILE = TaskProfile(
    name="research",
    prompt_template="research_agent.md",
    allowed_tools=["read_file", "read_project", "list_files", "web_search",
                   "web_fetch", "finish", "propose_subtasks"],
    write_permissions={
        # 调研产出笔记/报告，统一放 docs/；不让它碰 src/ tests/
        "single": ["docs/"],
        "Planner": [".harness/"],
        "Coder": ["docs/"],
        "Tester": ["docs/"],
        "Reviewer": [".harness/lessons.md"],
    },
    verify_method="llm_judge",
    linter="repetition",
)

WRITING_PROFILE = TaskProfile(
    name="writing",
    prompt_template="writing_agent.md",
    allowed_tools=["read_file", "read_project", "write_file", "apply_patch",
                   "list_files", "finish", "propose_subtasks"],
    write_permissions={
        "single": ["docs/"],
        "Planner": [".harness/"],
        "Coder": ["docs/"],
        "Tester": ["docs/"],
        "Reviewer": [".harness/lessons.md"],
    },
    verify_method="llm_judge",
    linter="repetition",
)

BUILTIN_PROFILES.update({"research": RESEARCH_PROFILE, "writing": WRITING_PROFILE})


def profile_names() -> tuple[str, ...]:
    """内置场景名，供 CLI choices 使用。"""
    return tuple(BUILTIN_PROFILES)


def load_profile(root: Path, name: str = DEFAULT_PROFILE) -> TaskProfile:
    """按名字加载场景：优先读 .harness/profiles/<name>.json，没有就用内置。

    文件优先的意义：用户想微调"可写路径"或"验收方式"时不用改代码。
    缺字段用内置补全（_deep_merge 式），不会因为少写一个键就崩。
    """
    if name in BUILTIN_PROFILES:
        base = BUILTIN_PROFILES[name]
    else:
        base = TaskProfile(name=name)

    path = root / PROFILE_DIR_NAME / f"{name}.json"
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return base          # 配置写坏不该让任务起不来
        merged = base.to_dict()
        for key, value in raw.items():
            if key in merged:
                merged[key] = value
        return TaskProfile(**merged)
    return base


# ==================== prompt 模板 ====================

# 占位符。用 {xxx} 而不是 %s / f-string：模板是给用户看的，
# 一眼能看出哪里会被替换。
PLACEHOLDERS = ("task_id", "task_title", "acceptance", "role", "role_note",
                "allowed_paths", "lessons", "resume_note", "hard_rules")

# 模板**必须**包含的：少了它们，注入的内容就没处放，而且看不出来。
# allowed_paths / role 不在此列 —— 它们已经体现在 hard_rules 与 role_note 里，
# 强制要求反而会让用户写的模板被迫重复。
REQUIRED_PLACEHOLDERS = ("task_id", "task_title", "acceptance", "lessons",
                         "hard_rules")


def render_template(text: str, **values: Any) -> str:
    """把占位符替换成实际内容。

    未提供的占位符替换成空串而不是抛异常 —— 用户自己写模板时
    漏掉一个键，不该让整个任务起不来。
    """
    for key in PLACEHOLDERS:
        text = text.replace(f"{{{key}}}", str(values.get(key, "")))
    return text


# 兜底模板：任何工作目录下都保证有一份完整结构。
# 为什么要有它：以前模板缺失时退回一个"看起来正常"的短 prompt，
# 结果 lessons / hard_rules / 角色说明全都没处注入 —— 模型失去所有约束，
# 而且表面上完全看不出来。兜底必须自带全部占位符。
FALLBACK_TEMPLATE = """你是 Forgehand（锻匠）的执行者，在一个隔离工作区里完成任务。

## 工作方式
每步只输出一个工具调用，完成后用 finish 收尾并给出摘要。
不要为了让验收通过而放宽标准、删除检查项或绕过规则。

## 素材（assets/）
`assets/` 可写；二进制素材（PNG / JPG / GLB / STL 等）只给路径，不要 read_file。
占位图请写生成脚本再执行；`.obj` / `.gltf` / `.svg` 等文本格式可以直接写。

## 你的角色
{role}
{role_note}

## 硬约束
{hard_rules}

## 当前任务
- ID: {task_id}
- 标题: {task_title}
- 验收标准:
{acceptance}

## 历史经验
{lessons}
{resume_note}
"""


def bundled_scene_dir() -> Path:
    """随包分发的场景模板目录。

    打包成 exe 后用户目录里没有 `src/prompts/scenes`（那是只读资源），
    所以模板必须从 bundle 里取，再由 ensure_profile_dirs 播种到 .harness。
    """
    return runtime.resource_path("src", "prompts", "scenes")


def load_prompt_template(root: Path, profile: TaskProfile) -> str:
    """读场景的 prompt 模板；找不到就用内置兜底。

    四层：用户改过的 .harness/prompts → 随包场景模板 → 旧位置
    single_agent.md → 内置兜底。

    为什么把"随包场景模板"排在旧位置之前：`src/prompts/single_agent.md`
    是早期遗留文件，**没有占位符** —— 用它的话任务标题、验收标准、经验
    全都没处注入，而且表面上完全看不出来（真实踩过）。随包模板都带
    完整占位符，兜底也带。
    """
    path = root / PROMPT_DIR_NAME / profile.prompt_template
    if path.is_file():
        return path.read_text(encoding="utf-8")
    bundled = bundled_scene_dir() / profile.prompt_template
    if bundled.is_file():
        return bundled.read_text(encoding="utf-8")
    legacy = root / "src" / "prompts" / "single_agent.md"
    if legacy.is_file():
        return legacy.read_text(encoding="utf-8")
    return FALLBACK_TEMPLATE


def seed_prompt_templates(root: Path) -> list[str]:
    """把随包场景模板播种到 .harness/prompts（只补缺失的，覆盖用户改过的）。

    返回新建的文件名。打包版第一次启动时靠它拿到可用模板 ——
    否则会退回没有占位符的旧模板，任务信息注入全部失效。
    """
    target_dir = root / PROMPT_DIR_NAME
    target_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for scene in BUILTIN_PROFILES.values():
        source = bundled_scene_dir() / scene.prompt_template
        target = target_dir / scene.prompt_template
        if target.is_file() or not source.is_file():
            continue
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        created.append(scene.prompt_template)
    return created


def ensure_profile_dirs(root: Path) -> None:
    """建好 profiles / prompts 目录，并把随包模板播种进去。"""
    (root / PROFILE_DIR_NAME).mkdir(parents=True, exist_ok=True)
    (root / PROMPT_DIR_NAME).mkdir(parents=True, exist_ok=True)
    seed_prompt_templates(root)
