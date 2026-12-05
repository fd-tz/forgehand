"""构建《项目介绍与代码印证》PDF。

所有代码块都由 snippets.py 从真实源码抽取，不手工抄写 —— 手工抄必漂移。
流程：抽取（带守卫） → 填充骨架 → 写 HTML → 渲染质检 → 生成 PDF。
任一步失败即非 0 退出，不产出可疑的文档。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from snippets import (  # noqa: E402
    SnippetError,
    build,
    load_manifest,
    save_manifest,
    to_html,
)

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
SKELETON = DOCS / "intro_body.html"
# 模板提供全部样式（含内嵌字体与配色），仓库内留一份副本保证可离线复现
TEMPLATES = [DOCS / "_template_report.html", Path("/data/workspace/tpl/report.html")]
OUTPUT_HTML = ROOT.parent / "forgehand_intro.html"
OUTPUT_PDF = DOCS / "Forgehand_项目介绍与代码印证_P4.pdf"
QUALITY = Path("/data/skills/pdf/scripts/check_render_quality.js")
# 没有 html_to_pdf 时的本机兜底：Edge / Chrome 的 headless 打印。
BROWSER_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
]
ANCHOR = "<!--CODE_CHAPTERS-->"

F = "src/core/"
H = "src/harness/"
O = "src/harness/orchestrator.py"

# (片段ID, 文件, 抽取参数, 代码栏右侧说明)
CHAPTERS: list[dict] = [
    {
        "title": "代码印证 · 安全边界由代码强制",
        "lead": "模型只输出 JSON，真正碰文件系统的是工具层。下面三段是安全边界的物理基础："
                "路径能不能走、资源能吃多少、哪些文件碰都不能碰。",
        "items": [
            ("sandbox_resolve", F + "sandbox.py", {"name": "resolve_path"}, "路径白名单：解析后必须仍在基准目录内，防 ../ 穿越"),
            ("sandbox_limits", F + "sandbox.py", {"name": "_apply_limits"}, "资源上限：CPU / 内存 / 进程数 / 单文件大小"),
            ("sandbox_sensitive", F + "sandbox.py", {"name": "is_sensitive"}, "敏感文件名单：.env / 私钥 / 凭证文件"),
        ],
    },
    {
        "title": "代码印证 · 写权限与审计",
        "lead": "权限判断必须放在工具层。放在 prompt 里等于请模型自觉，"
                "而模型为了让测试变绿改测试，比改业务代码更隐蔽。",
        "items": [
            ("tools_perm", F + "tools.py", {"name": "WRITE_PERMISSION", "kind": "var"}, "写权限表：P1 分角色后 Coder 不得写 tests/"),
            ("tools_check", F + "tools.py", {"name": "_check_write_permission"}, "越权写入在工具层直接拒绝，不进模型的重试循环"),
            ("tools_shrink", F + "tools.py", {"name": "_shrink_test_output"}, "测试日志压缩：只留失败相关行，截断到 30 行"),
            ("tools_audit", F + "tools.py", {"name": "_audit"}, "审计日志：谁、什么参数、结果大小、耗时，Key 已脱敏"),
        ],
    },
    {
        "title": "代码印证 · 缓存与外置",
        "lead": "缓存键最容易写错的地方，是只用 git HEAD —— "
                "改了文件但没 commit 时 HEAD 不变，读到的会是旧代码，而且是静默的。",
        "items": [
            ("cache_key", F + "cache.py", {"name": "cache_key"}, "缓存键 = 工具名 + 参数 + 内容指纹 + HEAD 兜底"),
            ("cache_fingerprint", F + "cache.py", {"name": "file_fingerprint"}, "内容指纹取 mtime_ns + size，不读全文"),
            ("cache_ext", F + "cache.py", {"name": "externalize"}, "超阈值落盘，历史只留摘要与路径"),
            ("cache_quota", F + "cache.py", {"name": "_enforce_quota"}, "目录配额：超限时按 mtime 做 LRU 清理"),
        ],
    },
    {
        "title": "代码印证 · 预算护栏",
        "lead": "止损要给得出「为什么、做完了什么、下一步怎么办」。"
                "另外注意：联网检索按次计费，不消耗 token，所以它单独计数。",
        "items": [
            ("guard_sugg", F + "guard.py", {"name": "SUGGESTIONS", "kind": "var"}, "每种止损原因对应的可执行建议"),
            ("guard_call", F + "guard.py", {"name": "consume_call"}, "按次计费单独计数，token 护栏管不到它"),
            ("guard_err", F + "guard.py", {"name": "record_error"}, "连续相同错误达到阈值即止损"),
            ("guard_abort", F + "guard.py", {"name": "abort"}, "结构化 abort：原因 + 已完成 + 建议 + 可否续预算"),
        ],
    },
    {
        "title": "代码印证 · 任务状态机",
        "lead": "任务只能改状态，不能删、不能改描述 —— 防 Agent 把难题「改没」。"
                "同时 done 是终态：验收通过的结论不允许事后被抹掉。",
        "items": [
            ("tasks_trans", H + "tasks.py", {"name": "TRANSITIONS", "kind": "var"}, "状态迁移表：done 与 superseded 均为终态"),
            ("tasks_change", H + "tasks.py", {"name": "change_status"}, "开工必须有验收标准；作废必须人工确认"),
            ("tasks_revise", H + "tasks.py", {"name": "revise"}, "修订 = 新建带 revision 的任务，旧任务保留可追溯"),
        ],
    },
    {
        "title": "代码印证 · 经验库与外循环",
        "lead": "经验库最容易变成噪声：同一个坑被写十遍，读的人反而被淹没。"
                "所以写入前去重，读取时限量。",
        "items": [
            ("lessons_append", H + "lessons.py", {"name": "append"}, "写前相似度去重：命中则合并计数，不新增条目"),
            ("lessons_context", H + "lessons.py", {"name": "context_block"}, "读取限量：最近 10 条 + 标签命中 3 条，不读全量"),
            ("loop_verify", H + "verification.py", {"name": "_verify"}, "按场景验收：命令 + lint + 评审；没有标准则不放行"),
            ("loop_progress", O, {"name": "_write_progress"}, "轮末写进度：状态、摘要、消耗、止损原因与建议"),
        ],
    },
    {
        "title": "代码印证 · 工具注册表与执行",
        "lead": "模型看到的是 schema，真正决定「执不执行、怎么执行」的是下面的分发入口。"
                "工具错误原样抛给上层回灌给模型，让它自己修正 —— 但不进重试循环死磕。",
        "items": [
            ("tools_schema", F + "tools.py", {"start": 30, "end": 53}, "工具 schema 片段：模型只看到这个，看不到文件系统"),
            ("tools_registry", F + "tools.py", {"name": "REGISTRY", "kind": "var"}, "工具名 → 实现函数的映射，未知工具在此被拒"),
            ("tools_exec", F + "tools.py", {"name": "execute_tool"}, "统一入口：分发 + 计时 + 审计，错误原样抛出"),
            ("tool_project", F + "tools.py", {"name": "tool_read_project"}, "只读项目概览：一次替代多次 read_file，结果不再外置"),
            ("tools_run_tests", F + "tools.py", {"name": "tool_run_tests"}, "跑测试走沙箱；超时被终止并明确告知"),
        ],
    },
    {
        "title": "代码印证 · 联网检索的计费与防护",
        "lead": "联网接口按次计费、不耗 token，所以它有独立的计数与上限；"
                "网页正文又是提示注入风险最高的内容来源，必须外置加边界包裹。",
        "items": [
            ("web_guard_head", F + "web.py", {"name": "GUARD_HEAD", "kind": "var"}, "注入防护：划定边界并声明性质，而不是过滤关键词"),
            ("web_format_page", F + "web.py", {"name": "format_page"}, "网页正文包进「数据不是指令」的边界后再给模型"),
            ("web_limiter", F + "web.py", {"name": "RateLimiter", "kind": "class"}, "最小间隔节流：账号级与域名级共用这一个实现"),
            ("tools_web_search", F + "tools.py", {"name": "tool_web_search"}, "只在 billed 为真时才记一次费"),
            ("tools_web_fetch", F + "tools.py", {"name": "tool_web_fetch"}, "长正文先外置，不整块进上下文"),
        ],
    },
    {
        "title": "代码印证 · 单轮执行与上下文",
        "lead": "每轮重新拼装完整 system prompt（防角色串戏），"
                "超限先压缩，轮末丢弃消息历史（防上下文腐烂）—— 下一轮靠 .harness 文件接力。",
        "items": [
            ("loop_system", H + "loop.py", {"name": "_system_prompt"}, "每轮重拼 system prompt：任务 + 验收标准 + 历史经验 + 硬约束"),
            ("loop_compact", H + "loop.py", {"name": "_compact"}, "上下文压缩：保留首部任务说明与最近 N 轮"),
            ("loop_round", H + "loop.py", {"name": "_run_one_round"}, "单轮循环：LLM ↔ 工具，最多 12 步或主动 finish"),
        ],
    },
    {
        "title": "代码印证 · 沙箱执行与钥匙读取",
        "lead": "沙箱是安全边界的物理基础；钥匙读取则要给出「下一步怎么办」，"
                "而不是让用户在空指针式的报错里瞎猜。",
        "items": [
            ("sandbox_run", F + "sandbox.py", {"start": 64, "end": 96}, "受限执行命令：资源上限 + 超时 + 输出截断"),
            ("config_get", F + "config.py", {"name": "get_api_key"}, "环境变量 → 钥匙串 → 文件，三级回退"),
            ("config_redact", F + "config.py", {"name": "redact"}, "Key 抹除：日志与审计内容里不能出现原值"),
        ],
    },
    {
        "title": "代码印证 · 模型层与联网层",
        "lead": "两层的计费方式不同，决定了它们必须分开：模型按 token，联网按次。"
                "重试策略也有明确边界 —— 不是所有失败都该重试。",
        "items": [
            ("llm_chat", F + "llm.py", {"name": "chat"}, "408/429/5xx 退避重试；402/401 立即失败"),
            ("llm_parse", F + "llm.py", {"name": "_parse_response"}, "usage 缺失时按字符粗估，绝不静默记 0"),
            ("web_url", F + "web.py", {"name": "validate_url"}, "URL 校验：http/https、含 host、无用户名密码"),
            ("web_search", F + "web.py", {"name": "search"}, "空结果不计费；count 不影响单价"),
        ],
    },
    {
        "title": "代码印证 · 入口与钥匙",
        "lead": "入口层负责两件事：把 Key 安全地放好，以及出错时给出完整 traceback —— "
                "兜底不要多层套娃，否则真正的原因会被吞掉。",
        "items": [
            ("config_key", F + "config.py", {"name": "set_api_key"}, "钥匙串优先，缺失时降级为 0o600 文件"),
            ("main_stdin", "src/main.py", {"name": "read_key_from_stdin"}, "Key 从 stdin 读：命令行参数会进 shell history"),
            ("main_guard", "src/main.py", {"name": "validate_args"}, "参数守卫：旧写法 --set-key sk-xxx 显式报错，不静默忽略"),
            ("main_load", "src/main.py", {"name": "_load_loop"}, "构造循环驱动器：Key 缺失在此给出明确下一步"),
            ("term_abort", "src/ui/terminal.py", {"name": "abort_report"}, "终端侧的结构化止损报告"),
        ],
    },
    {
        "title": "代码印证 · 回归测试即文档",
        "lead": "下面两条测试对应本轮修掉的硬伤。它们存在的意义是："
                "以后谁再把约束改松，测试会立刻叫出来。",
        "items": [
            ("test_prefix", "tests/test_guard.py", {"name": "test_coder_can_write_project_dirs_but_not_tests"}, "前缀判断必须是 startswith，不能退化成包含判断"),
            ("test_done", "tests/test_tasks.py", {"name": "test_done_is_terminal_for_every_target"}, "done 是终态，不能迁往任何状态"),
            ("test_sugg", "tests/test_guard.py", {"name": "test_every_abort_reason_has_specific_suggestions"}, "所有止损原因都要有针对性建议"),
            ("test_key_arg", "tests/test_main.py", {"name": "test_guard_rejects_key_as_argument"}, "Key 不能作为命令行参数传入"),
            ("test_cache_key", "tests/test_guard.py", {"name": "test_cache_key_changes_when_content_changes"}, "改了文件没 commit，缓存键也必须变"),
            ("test_billing", "tests/test_web.py", {"name": "test_search_empty_results_not_billed"}, "空结果不计费，护栏不能虚高"),
        ],
    },
    {
        "title": "代码印证 · 角色编排（P1）",
        "lead": "P1 把单 Agent 拆成 Planner / Coder / Tester / Reviewer。"
                "关键不是「多调几次模型」，而是让**写代码的人不能验收自己** —— "
                "Coder 写不了 tests/，Tester 改不了 src/，这条由工具层强制，不靠自觉。",
        "items": [
            ("tools_role_tools", F + "tools.py", {"name": "ROLE_TOOLS", "kind": "var"}, "按角色裁剪工具：Planner 看不到 write_file，Coder 看不到 propose_subtasks"),
            ("tools_propose", F + "tools.py", {"name": "tool_propose_subtasks"}, "Planner 只能通过它追加子任务，不能改写已有任务"),
            ("tools_validate_specs", F + "tools.py", {"name": "validate_subtask_specs"}, "全量校验后才落盘：不留半截子任务"),
            ("tasks_subtasks", H + "tasks.py", {"name": "add_subtasks"}, "未写 depends_on 时自动串链：串行顺序由任务图强制"),
            ("loop_pipeline", H + "orchestrator.py", {"name": "run_pipeline"}, "Planner 拆任务 → 依赖链串行执行 → 子任务全 done 父任务才 done"),
            ("loop_system", H + "loop.py", {"name": "_system_prompt"}, "每轮按角色重拼 prompt；可写路径按角色动态给出"),
        ],
    },
    {
        "title": "代码印证 · 工作区隔离与续跑（P1）",
        "lead": "两处都是真实事故：工作区共享会把上一个任务的文件一起导出到桌面；"
                "撞了步数上限却因验收碰巧通过而被标成 done，用户事后就找不到可续任务了。",
        "items": [
            ("loop_workspace_for", H + "loop.py", {"name": "workspace_for"}, "任务间隔离、子任务继承祖先工作区；ID 里的非法字符消毒"),
            ("loop_step_limit", H + "loop.py", {"name": "_step_limit_exceeded"}, "step_limit 与轮次上限分开：可调的旋钮不同，混用会误导"),
            ("tasks_can_resume", H + "tasks.py", {"name": "can_resume", "kind": "property"}, "撞上限可续，验收失败不可续 —— 后者再给额度只是重复烧钱"),
            ("test_blocked", "tests/test_workspace.py", {"name": "test_step_limit_marks_blocked_even_if_verify_passes"}, "回归：验收恰好通过也必须标 blocked"),
        ],
    },
    {
        "title": "代码印证 · 交互式菜单（P1）",
        "lead": "命令行能力保留，但不强记参数也能用。用纯 input() 而不是 curses —— "
                "Windows 的 Python 通常没有 _curses，引入它等于把最常用的平台排除掉。",
        "items": [
            ("menu_items", "src/ui/menu.py", {"name": "ITEMS", "kind": "var"}, "菜单项：状态 / 新建 / 执行 / 编排 / 续跑 / Key / 自检"),
            ("menu_resume", "src/ui/menu.py", {"name": "action_resume"}, "只列出真能续的任务，不对着「没有可续任务」发呆"),
            ("main_bare", "src/main.py", {"name": "_is_bare_invocation"}, "不带参数就进菜单；help 解决不了「我现在该干哪一步」"),
        ],
    },
    {
        "title": "代码印证 · 独立验收与日志（P1）",
        "lead": "Reviewer 看 diff 不看全文，且**没审全就不许放行** —— "
                "这是 A3 的落地：截断后的 diff 让模型输出 LGTM，等于最后一道关在最"
                "需要它时静默失效。日志则与审计分开：审计记工具，日志记流程。",
        "items": [
            ("review_approved", F + "review.py", {"name": "approved", "kind": "property"}, "coverage 非 full 一律不放行；有 blocker 也不放行"),
            ("review_split", F + "review.py", {"name": "split_diff"}, "按文件边界分片，绝不从半个 diff 中间切断"),
            ("review_parse", F + "review.py", {"name": "parse_review"}, "解析不出结论时默认「没审过」，绝不默认「通过」"),
            ("review_findings", F + "review.py", {"name": "parse_findings"}, "findings 坏数据跳过而非整次失败"),
            ("review_aggregate", F + "review.py", {"name": "aggregate"}, "多片聚合取最差：任一片 partial 则整体 partial"),
            ("logger_event", F + "logger.py", {"name": "LogEvent", "kind": "class"}, "结构化事件：级别 / 阶段 / 任务 / 角色 / 附加数据"),
            ("logger_html", F + "logger.py", {"name": "render_html"}, "可视化：单文件 HTML，不引外部资源，离线可看"),
            ("tools_writer", F + "tools.py", {"name": "_check_write_permission"}, "单一写者令牌：令牌被别人持有时拒绝写入"),
        ],
    },
    {
        "title": "代码印证 · 4xx 自查与重试（P1）",
        "lead": "4xx 传统上不该重试（客户端错误），但现实里有大量偶发 40x —— "
                "网关抖动、鉴权缓存未同步、代理拦截。一律不重试会白白丢掉本可成功的"
                "请求；盲目重试又有害（401/402 重试十次纯属浪费且误导）。\n"
                "策略是：**先自查，能确诊的别重试，网络没问题的按上限重试**。",
        "items": [
            ("netcheck_classify", F + "netcheck.py", {"name": "classify"}, "自查能确诊的 401/402：重试一万次也不会变对"),
            ("netcheck_should", F + "netcheck.py", {"name": "should_retry"}, "决策：确诊不重试、网络不通不重试、其余按上限重试"),
            ("netcheck_connectivity", F + "netcheck.py", {"name": "check_connectivity"}, "只做 DNS + TCP：能收到 40x 本身就证明服务活着"),
            ("netcheck_backoff", F + "netcheck.py", {"name": "backoff_seconds"}, "4xx 短退避、5xx 指数退避并封顶"),
            ("llm_retry", F + "llm.py", {"name": "chat"}, "重试循环：确诊即报错，4xx 先自查再决定"),
        ],
    },
    {
        "title": "代码印证 · 过程展示（P1）",
        "lead": "一次任务要跑十几步工具调用、耗时几十秒。中间只有「开始执行」一行的话，"
                "用户无法区分它是**在跑**还是**卡住了** —— 这是最容易让人以为程序死了"
                "的场景。过程可见既是体验问题，也是排障依据。",
        "items": [
            ("progress_call", "src/ui/progress.py", {"name": "tool_call"}, "每步可见：工具名 + 参数摘要"),
            ("progress_result", "src/ui/progress.py", {"name": "tool_result"}, "结果摘要 + 耗时；失败单独标记"),
            ("progress_brief", "src/ui/progress.py", {"name": "args_brief"}, "只挑最有信息量的键，值截断"),
            ("loop_emit", H + "loop.py", {"name": "_emit"}, "用 getattr 转发；展示器出错一律吞掉"),
        ],
    },
    {
        "title": "代码印证 · 上下文工程（MLA / MoE / RL）",
        "lead": "借 DeepSeek 的**工程哲学**而非模型结构：\n"
                "**MLA** —— 用紧凑表示承载同样信息，而不是超限就丢弃；\n"
                "**MoE** —— 不是所有东西都进上下文，只激活与当前角色相关的；\n"
                "**RL** —— 能力从自身失败经验里长出来，而不是靠人手工堆 prompt。",
        "items": [
            ("ctx_compact", "src/core/context.py", {"name": "compact_history"}, "压缩不是丢弃：旧轮次压成结构化摘要行"),
            ("ctx_summarize", "src/core/context.py", {"name": "summarize_tool_result"}, "取首行：多数工具输出第一行就是结论"),
            ("ctx_nogain", "src/core/context.py", {"name": "_has_gain"}, "无收益时不压缩，避免负优化"),
            ("ctx_moe", "src/core/context.py", {"name": "lessons_for_role"}, "稀疏激活：只给当前角色相关的经验"),
            ("loop_record", O, {"name": "_record_lesson"}, "RL 环境：每次失败都沉淀可执行规则"),
        ],
    },
    {
        "title": "代码印证 · TaskProfile 场景机制（P1 抽取）",
        "lead": "核心引擎（Ralph 循环、预算护栏、状态机、外置压缩）是 100% 通用的，"
                "但目前有四处把「写代码」写死了：\n"
                "① prompt 里写死「可写路径 src/ 与 tests/」；② 验收只认命令行；\n"
                "③ lint 只认代码垃圾；④ 沙箱只防路径穿越与死循环。\n"
                "拿去做「写调研报告」，这套 prompt 会让模型非常困惑。\n\n"
                "P1 阶段**只抽取不改逻辑**：code 场景行为与之前完全一致，"
                "但换场景只需加一个 json / md，不用改 Python。",
        "items": [
            ("pf_dataclass", "src/core/profile.py", {"name": "TaskProfile", "kind": "class"}, "五个插头：prompt / 工具 / 可写路径 / 验收 / lint"),
            ("pf_code", "src/core/profile.py", {"name": "CODE_PROFILE", "kind": "var"}, "代码场景预设：与现有行为完全一致"),
            ("pf_load", "src/core/profile.py", {"name": "load_profile"}, "文件优先；JSON 写坏不崩，退回内置"),
            ("pf_template", "src/core/profile.py", {"name": "load_prompt_template"}, "缺文件时兜底必须自带全部占位符"),
            ("pf_render", "src/core/profile.py", {"name": "render_template"}, "漏填不崩；未知占位符保持原样便于发现错误"),
            ("loop_prompt", H + "loop.py", {"name": "_system_prompt"}, "只读模板 + 填占位符，不再硬编码句子"),
        ],
    },
    {
        "title": "代码印证 · 模块拆分（P1 收尾）",
        "lead": "loop.py 涨到 884 行后超出单文件 400-800 的约定，把**编排**拆了出去：\n"
                "它关心的是「谁先谁后、能不能放行」，而 loop 关心的是"
                "「这一轮怎么跟模型对话」—— 职责本就不同。\n\n"
                "用 **mixin** 而不是独立类：这些方法大量依赖 self.guard / "
                "self._execute_task，独立成类要把整个 loop 传进去，"
                "所有调用点（含测试）都得改。mixin 换来零改动的拆分成本。",
        "items": [
            ("orch_mixin", H + "orchestrator.py", {"start": 24, "end": 55}, "用 mixin 而非独立类：换零改动的拆分成本"),
            ("orch_review", H + "orchestrator.py", {"start": 106, "end": 148}, "没审全就不放行：coverage=partial 一律拦下"),
            ("orch_chunk", H + "orchestrator.py", {"name": "_review_chunk"}, "调用失败 = 没审，绝不当成审过了"),
            ("res_result", H + "results.py", {"name": "RoundResult", "kind": "class"}, "单独成文件：打断 loop ↔ orchestrator 的循环导入"),
        ],
    },
    {
        "title": "代码印证 · 预算与取回（P1 实测修正）",
        "lead": "这一章全部来自真实日志里暴露的问题，不是凭空设计：\n"
                "① 改 DEFAULT_CONFIG 对已有 config.json **无效** —— "
                "用户撞墙时报「上限 50000」，而代码默认早就是 500000；\n"
                "② 模型照提示去读 .agent_cache/ext-xxx.txt 却报「文件不存在」；\n"
                "③ run_tests 收到「tests/x.py -q」把整体当路径，"
                "报「找不到文件」而文件明明在。",
        "items": [
            ("cfg_migrate", "src/core/config.py", {"name": "MIGRATIONS", "kind": "var"}, "过期配置升级表：只升比默认更小的，尊重调大的"),
            ("cfg_upgrade", "src/core/config.py", {"name": "upgrade_config"}, "启动时升级，让旧用户也能拿到新默认值"),
            ("guard_reset", "src/core/guard.py", {"name": "reset_task"}, "每个任务独立预算：编排下 4 个角色各有 100K"),
            ("guard_session", "src/core/guard.py", {"name": "consume_tokens"}, "会话总账兜底，防编排失控无限烧钱"),
            ("tool_external", "src/core/tools.py", {"name": "_is_external_ref"}, "只放开 ext-*.txt，不是整个 .agent_cache"),
            ("tool_target", "src/core/tools.py", {"name": "_clean_test_target"}, "丢弃 - 开头项，堵住 target 注入"),
        ],
    },
    {
        "title": "代码印证 · 节流与续跑恢复（P1 实测修正）",
        "lead": "用户实测：\n"
                "**单对话体（单 Agent）从不失败，多对话体（编排）经常失败。**\n\n"
                "根因是间隔：单 Agent 每步之间要跑工具（测试几秒、写文件十几毫秒），"
                "天然有间隔；编排时 Planner → Coder → Tester → Reviewer 几乎无缝衔接，"
                "同一个 Key 连着打就被限流了。\n\n"
                "另一处更隐蔽：任务先因 budget_exceeded 停下（可续），"
                "续跑时网络抖了一下记成 llm_error，于是它**从可续列表消失** —— "
                "用户再点续跑只看到「没有可续跑的任务」，前面的钱全白花。",
        "items": [
            ("thr_wait", "src/core/throttle.py", {"name": "wait_before_call"}, "按距上次调用的时间差补间隔，不是无脑 sleep"),
            ("thr_state", "src/core/throttle.py", {"name": "_state", "kind": "var"}, "全局状态：同一进程内多次调用也要攒间隔"),
            ("thr_disable", "src/core/throttle.py", {"name": "disable"}, "测试必须能关掉，否则整套测试跑不完"),
            ("task_resumable", "src/harness/tasks.py", {"name": "RESUMABLE_REASONS", "kind": "var"}, "可续原因集中登记；llm_error 算环境问题"),
            ("task_canresume", "src/harness/tasks.py", {"name": "can_resume"}, "别用一串 and/or —— 靠优先级「碰巧正确」极易写错"),
            ("loop_abort", H + "loop.py", {"start": 638, "end": 659}, "技术错误记 last_error，不冲掉 last_abort"),
        ],
    },
    {
        "title": "代码印证 · 单文件拆分（P1 实测修正）",
        "lead": "任务 T-003 在第 7 步写了个 **13720 字符**的 pages.py，"
                "一步就把 100K 预算打穿 —— 不是预算不够，是单文件太大。\n\n"
                "对策是**让模型自己拆**，靠两层：\n"
                "① 动手前：prompt 写明「单文件 6000 字符以内、一个文件只做一件事」；\n"
                "② 写之后：write_file 发现超限就在返回值里给拆分提示，"
                "模型下一步自然会写进新文件。\n\n"
                "关键是**提示而不是拒绝** —— 内容已经生成完了，"
                "拒绝等于那些 token 全白花，而且它多半会原样重试。",
        "items": [
            ("tool_write", "src/core/tools.py", {"name": "tool_write_file"}, "超限给提示不拒绝：已生成的 token 不该白扔"),
            ("tool_maxchars", "src/core/tools.py", {"name": "_max_file_chars"}, "上限可配；0 表示不限制"),
            ("tool_splithint", "src/core/tools.py", {"name": "_split_hint"}, "给具体文件名例子，别只说「拆成多个模块」"),
        ],
    },
    {
        "title": "代码印证 · P2 场景化（Profile / Judge / 文字 lint）",
        "lead": "核心引擎不该绑死「写代码」：调研和写作共用同一套 Ralph 循环、"
                "预算护栏与状态机，只换四个插头 —— prompt、工具、可写路径、验收方式。\n\n"
                "验收的分派也随场景走：代码跑 pytest + ai-lint；文字跑重复句/套话检查，"
                "再由 LLM 评委给分。评委**只评文档、只调一次、材料封顶**，"
                "拿不到结论时一律判不通过。",
        "items": [
            ("profile_research", F + "profile.py", {"name": "RESEARCH_PROFILE", "kind": "var"}, "调研场景：只读 + 联网，产出写 docs/，验收走评审"),
            ("tool_plugins", F + "tools.py", {"name": "SCENARIO_TOOL_PLUGINS", "kind": "var"}, "工具注册表拆成核心 + 场景插件，插件只做收窄"),
            ("judge_call", F + "judge.py", {"name": "judge_documents"}, "LLM-as-a-Judge：一次调用、材料封顶、解析失败不放行"),
            ("text_check", F + "textlint.py", {"name": "check_text"}, "文字 lint：重复句与套话密度，确定性检查不花 token"),
        ],
    },
]


def load_template() -> str:
    """加载带样式的模板 HTML；找不到就直接失败，绝不产出无样式的文档。"""
    for path in TEMPLATES:
        if path.is_file():
            return path.read_text(encoding="utf-8")
    raise RuntimeError(f"找不到模板 HTML，已尝试: {[str(p) for p in TEMPLATES]}")


def collect() -> dict[str, object]:
    """抽取全部片段；任一守卫失败即抛错。"""
    snippets: dict[str, object] = {}
    for chapter in CHAPTERS:
        for sid, rel_path, kwargs, _caption in chapter["items"]:
            snippets[sid] = build(sid, rel_path, **kwargs)
    return snippets


def compute_facts() -> dict[str, str]:
    """从事实来源读出真值，供正文占位符替换使用。

    为什么必须有这一步：代码片段是从源码抽取的（有 G1–G5 守着），
    但正文里手写的"版本 / 测试数 / 预算阈值"没人管 —— 它们会悄悄过期。
    实际发生过：代码已是 0.6.0、预算已是 500000、测试已有 146 项，
    而 PDF 封面还印着 v0.1.0、50,000、71 项。
    """
    import ast

    version = re.search(r'^version\s*=\s*"([^"]+)"',
                        (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
                        re.MULTILINE)
    if version is None:
        raise RuntimeError("pyproject.toml 里找不到 version")

    count = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        count += sum(1 for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)
                     and node.name.startswith("test_"))

    sys.path.insert(0, str(ROOT))
    from src.core.config import DEFAULT_CONFIG

    budget = DEFAULT_CONFIG["budget"]
    return {
        "VERSION": version.group(1),
        "TEST_COUNT": str(count),
        "PER_TASK_TOKENS": f"{budget['per_task_tokens']:,}",
        "MAX_ROUNDS": str(budget["max_rounds"]),
        "MAX_BILLED_CALLS": str(budget["max_billed_calls"]),
    }


def substitute_facts(html_text: str) -> str:
    """替换占位符；有残留就报错，绝不静默留一个 __XXX__ 在文档里。"""
    for key, value in compute_facts().items():
        html_text = html_text.replace(f"__{key}__", value)

    left = re.findall(r"__[A-Z_]+__", html_text)
    if left:
        raise RuntimeError(f"正文中仍有未替换的占位符: {sorted(set(left))}")
    return html_text


def render(snippets: dict[str, object]) -> str:
    """把片段渲染成 HTML 章节。"""
    parts: list[str] = []
    for chapter in CHAPTERS:
        # 不强制换页：让代码连续排布，避免大表格被推走后留下整页空白
        parts.append('<section class="page-section">')
        parts.append(f'  <h1 class="sec">{chapter["title"]}</h1>')
        parts.append(f'  <p class="lead">{chapter["lead"]}</p>')
        for sid, _rel, _kw, caption in chapter["items"]:
            snippet = snippets[sid]
            parts.append(f'  <h4 class="snip-t">{caption}</h4>')
            parts.append("  " + to_html(snippet, caption=snippet.location))
        parts.append("</section>")
    return "\n".join(parts)


def _find_browser() -> str | None:
    """找一个可用于 headless 打印的 Chromium 浏览器。"""
    for candidate in BROWSER_CANDIDATES:
        if candidate.is_file():
            return str(candidate)
    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _render_pdf(html_path: Path, pdf_path: Path) -> bool:
    """HTML → PDF：优先 html_to_pdf，其次 Edge / Chrome headless。

    为什么需要兜底：html_to_pdf 与渲染质检脚本只在作者机器上存在；
    普通 Windows 用户没有它，构建会停在最后一步。Edge 是系统自带的，
    用于本机更新文档足够可靠。
    """
    html_to_pdf = shutil.which("html_to_pdf")
    if html_to_pdf:
        proc = subprocess.run(
            [html_to_pdf, "--source", str(html_path), "--target", str(pdf_path)],
            capture_output=True, text=True)
        print(proc.stdout.strip()[:300] or proc.stderr.strip()[:300])
        return proc.returncode == 0 and pdf_path.is_file()

    browser = _find_browser()
    if not browser:
        print("未找到 html_to_pdf / Edge / Chrome，无法生成 PDF。", file=sys.stderr)
        return False
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([
        browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=10000",
        f"--print-to-pdf={pdf_path}", html_path.as_uri(),
    ], capture_output=True, text=True, timeout=180)
    # Chromium 把 "N bytes written" 写到 stderr，返回码不可靠，直接看产物。
    ok = proc.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 0
    if not ok:
        print((proc.stderr or proc.stdout or "浏览器打印失败")[:600], file=sys.stderr)
    return ok


def main() -> int:
    try:
        snippets = collect()
    except SnippetError as exc:
        print(f"抽取失败: {exc}", file=sys.stderr)
        return 1

    # G5 在这里不阻塞：构建本身就是"重建文档"这个修复动作。
    # 真正的过期拦截在 --check 与 pytest 里，那里会要求先重建。
    stale = [sid for sid, s in snippets.items()
             if (prev := load_manifest().get(sid)) is not None
             and prev.get("source_sha") != s.source_sha]
    if stale:
        print(f"提示：以下片段的源文件已变更，本次重建将刷新基线: {stale}")

    skeleton = SKELETON.read_text(encoding="utf-8")
    if ANCHOR not in skeleton:
        print(f"骨架缺少锚点 {ANCHOR}", file=sys.stderr)
        return 1
    html_text = skeleton.replace(ANCHOR, render(snippets), 1)
    html_text = substitute_facts(html_text)
    template = load_template()
    if "<body" not in template:
        raise RuntimeError("模板缺少 body，无法合并")
    # 用 lambda 传 repl：正文里含 \d 等转义序列，直接当模板会被 re 解析
    html_text = re.sub(r"<body.*?</body>", lambda _m: html_text, template,
                       count=1, flags=re.DOTALL)

    css = """
  * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
  @page fullbleed { size: A4; margin: 0; @bottom-center { content: none; } }
  .fullbleed-page { page: fullbleed; width: 210mm; height: 297mm; position: relative;
                    overflow: hidden; break-after: page; page-break-after: always;
                    break-inside: avoid; page-break-inside: avoid; }
  .tag{ display:inline-flex; align-items:center; justify-content:center; line-height:1; }
  .code .bar .lang{ display:inline-flex; align-items:center; line-height:1; }
  .code h2 + .code{ margin-top:4px; }
  h2 + .code{ margin-top:2px; }
  h4.snip-t{ margin:10px 0 2px; color:var(--ink-soft); font-size:9.6pt; font-weight:700; break-after:avoid; }
</style>"""
    html_text = html_text.replace("</style>", css, 1)
    OUTPUT_HTML.write_text(html_text, encoding="utf-8")
    print(f"HTML 已生成: {OUTPUT_HTML}")

    save_manifest(snippets)
    print(f"manifest 已更新: {len(snippets)} 个片段")

    if QUALITY.is_file():
        report = OUTPUT_HTML.parent / "intro-quality.json"
        proc = subprocess.run(["node", str(QUALITY), "--source", str(OUTPUT_HTML),
                               "--report", str(report)], capture_output=True, text=True)
        print(proc.stdout.strip()[:600])
        if proc.returncode != 0:
            print("渲染质检未通过，不生成 PDF", file=sys.stderr)
            return 1
    else:
        print(f"提示：未找到渲染质检脚本 {QUALITY}，跳过质检，直接生成 PDF。")

    if not _render_pdf(OUTPUT_HTML, OUTPUT_PDF):
        return 1
    print(f"PDF 已生成: {OUTPUT_PDF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())