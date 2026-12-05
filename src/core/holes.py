"""固定小洞清单（CHG-25）：把"权限例外"集中成一张可审计、可单独开关的表。

为什么要有这张表：
    权限判断此前散在路径白名单、命令表、字符串匹配三处 —— 哪条口子开着、
    为什么开着，只能靠通读代码回答。审查批过"配置看起来生效、实际没接线"
    那种假象，所以这里只做一件事：**每个例外登记成一条数据**，
    执行前只查表，不在循环里写 if。

「固定」两个字的含义：
    洞的形状（谁能触发、落到哪、参数能填什么）在配置期写死，
    不随任务、不随模型输出、不随轮次变化。模型能填的只有洞里的参数，
    参数形状也固定。能被模型一句话改大的，就不叫小洞。

与 CHG-21~23 红线的关系：
    这张表不新增能力，只是把**已经存在**的例外显式化。关掉某一条
    立刻生效（不用回滚整条权限逻辑），这也是它最实用的一点。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 洞的 id 常量：字符串在代码里写错不会报错，集中成常量至少能被静态搜到。
ASSETS_WRITE = "ASSETS_WRITE"
ENV_PREFIX = "ENV_PREFIX"
EXT_RETRIEVE = "EXT_RETRIEVE"
NET_ENDPOINT = "NET_ENDPOINT"
LOCAL_BINARY = "LOCAL_BINARY"
PY_INLINE = "PY_INLINE"
EXPORT = "EXPORT"
INLINE_COMPLETION = "INLINE_COMPLETION"
PROJECT_ROOT_SELECT = "PROJECT_ROOT_SELECT"


@dataclass(frozen=True)
class Hole:
    """一条固定小洞。七个字段与施工单的规格模板一一对应。"""
    id: str
    trigger: str          # 谁触发：哪个工具 / 哪条路径
    target: str           # 落哪：解析后按段判定的目标范围
    shape: str            # 参数形状：模型能填什么、不能填什么
    side_effect: str      # 副作用：出界之后会发生什么
    allowed_with: tuple[str, ...]   # 允许与哪些洞组合（其余组合默认拒绝）
    audit: str            # 审计字段：tool_call 行里的 hole=
    enabled: bool         # 代码层默认是否开启


# 默认最小集：★ 三条开启；网络端点 / 本机二进制留插头，靠 config 二次门控。
HOLES: dict[str, Hole] = {
    ASSETS_WRITE: Hole(
        id=ASSETS_WRITE,
        trigger="write_file / apply_patch（Coder、single）",
        target="【workspace】/assets/**（resolve 后按路径段判定）",
        shape="path 可填但必须落在 assets/ 段内；content 限文本；二进制只允许由已登记脚本产出",
        side_effect="导出时随工作区复制到桌面（已登记组合 C2）",
        allowed_with=(PY_INLINE, EXPORT),
        audit="hole=ASSETS_WRITE",
        enabled=True,
    ),
    ENV_PREFIX: Hole(
        id=ENV_PREFIX,
        trigger="验收命令解析（split_env）",
        target="只转 subprocess 的 env；剥前缀后 argv[0] 仍查固定命令表",
        shape=r"^\w+=\S+ 前缀，可连续多个；值只进 env，绝不进 argv",
        side_effect="无（不改工作区；环境变量只影响子进程）",
        allowed_with=(PY_INLINE,),
        audit="hole=ENV_PREFIX",
        enabled=True,
    ),
    EXT_RETRIEVE: Hole(
        id=EXT_RETRIEVE,
        trigger="read_file 取回系统外置的 ext-*.txt",
        target="仅 .agent_cache 目录；解析后位置 + 文件名双判定",
        shape="path 限 ext-<id>.txt 形式，且文件必须真实存在于受控缓存目录",
        side_effect="把全文取回上下文（会占 token，但不写盘）",
        allowed_with=(ASSETS_WRITE, PY_INLINE),
        audit="hole=EXT_RETRIEVE",
        enabled=True,
    ),
    NET_ENDPOINT: Hole(
        id=NET_ENDPOINT,
        trigger="web_search / web_fetch",
        target="固定 api.deepseek.com + 固定 path + 固定 method（不是「能联网」）",
        shape="query / url 可填；不提供自定义 host、method、headers",
        side_effect="产生按次计费调用（由 budget.max_billed_calls 兜底）",
        allowed_with=(),
        audit="hole=NET_ENDPOINT",
        enabled=True,     # 仍需 config.web.enabled 二次门控
    ),
    LOCAL_BINARY: Hole(
        id=LOCAL_BINARY,
        trigger="mcp_call（本机已装的 MCP server）",
        target="仅 config.mcp.servers 里登记的命令，固定绝对路径",
        shape="server / tool 必须在白名单内；arguments 只做转发，不改命令",
        side_effect="在沙箱外跑本机进程；默认关，需显式配置",
        allowed_with=(),
        audit="hole=LOCAL_BINARY",
        enabled=True,     # 仍需 config.mcp.enabled 二次门控
    ),
    PY_INLINE: Hole(
        id=PY_INLINE,
        trigger="验收命令里的 python -c（参数完全由模型生成）",
        target="工作区内；无网络；输出截断",
        shape="命令字符串原样交给沙箱；**回显侧**只给退出码 / 断言结果 / 前 N 行",
        side_effect="等于执行任意 Python —— 这是当前最大的洞，靠回显过滤收窄",
        allowed_with=(ASSETS_WRITE, ENV_PREFIX, EXT_RETRIEVE),
        audit="hole=PY_INLINE",
        enabled=True,
    ),
    EXPORT: Hole(
        id=EXPORT,
        trigger="任务完成后导出到桌面",
        target="父任务全部完成时导出一次；目录名统一消毒",
        shape="无模型参数；只复制工作区内容",
        side_effect="把工作区（含 assets/）复制到桌面",
        allowed_with=(ASSETS_WRITE,),
        audit="hole=EXPORT",
        enabled=True,
    ),
    # v1.8 §9：补全是"人打字 → 模型建议 → Tab → 文件"，与 Agent 的写入流
    # 方向相反但共用同一套 +N -M / 指纹 / 单写者 / 变更流。默认关：
    # 它会悄悄烧用户 Key 的钱，必须先由用户在配置里打开并设会话上限。
    INLINE_COMPLETION: Hole(
        id=INLINE_COMPLETION,
        trigger="编辑器（用户打字触发），不是 Agent",
        target="固定端点 + 固定 path/method；响应只回显，不落盘",
        shape="prompt ≤2K 光标窗口 + 符号表；max_tokens ≤128；停止符固定",
        side_effect="Tab 采纳 → 转 write_file → 单写者 / 变更流 / 指纹失效（组合 C3）",
        allowed_with=(ASSETS_WRITE,),
        audit="editor_event | kind=SUGGEST/ACCEPT | hole=INLINE_COMPLETION",
        # 补全默认走本地词表（不调模型、不花 Key）；这个模型补全接口保留，
        # 需要时把 config.holes.INLINE_COMPLETION 打开即可。
        enabled=False,
    ),
    # 选项目根是"人点的那一下"：允许，但要留下审计事件。
    PROJECT_ROOT_SELECT: Hole(
        id=PROJECT_ROOT_SELECT,
        trigger="用户在工作台选择项目根目录（原生文件夹对话框）",
        target="任意已存在目录；新根只作为白名单基准，Agent 不能自己改根",
        shape="一个绝对路径；中文 / 空格走 Path.resolve()，不拼字符串",
        side_effect="切换后重建上下文：缓存索引、续跑快照、洞启用态、成本累计、写者令牌",
        allowed_with=(),
        audit="hole=PROJECT_ROOT_SELECT",
        enabled=True,
    ),
}

# 已登记的组合闭包。单个洞都安全、两个洞一叠可能等于全开，
# 所以组合必须显式登记：C1 = 素材生成，C2 = 素材随导出扩散。
ALLOWED_COMBOS: dict[frozenset[str], str] = {
    frozenset({ASSETS_WRITE, PY_INLINE}): "C1 代码生成素材（写脚本 → 产出二进制落 assets/）",
    frozenset({ASSETS_WRITE, EXPORT}): "C2 素材随导出复制到桌面",
    frozenset({ASSETS_WRITE, INLINE_COMPLETION}): "C3 Tab 采纳补全 → 走同一条写入流",
}

# 参与组合判定的"特权洞"。读通道类（EXT_RETRIEVE）与联网（NET_ENDPOINT）
# 不参与：它们不改工作区，"先查网页再跑 python -c 验收"是正常路径，
# 把它们拉进闭包只会误杀。真正需要闭包的是"写素材 + 执行"这类叠加。
COMBO_HOLES = frozenset({ASSETS_WRITE, PY_INLINE, LOCAL_BINARY, EXPORT,
                         INLINE_COMPLETION})


class HoleDenied(PermissionError):
    """某个固定小洞关闭，或组合未登记。"""


def get(hole_id: str) -> Hole:
    """按 id 取洞；未登记直接抛 KeyError —— 拼错的 id 不该静默变成"允许"。"""
    return HOLES[hole_id]


def enabled(hole_id: str, cfg: dict[str, Any] | None = None) -> bool:
    """洞是否开启。config 里的 `holes.<id>` 覆盖代码默认值。"""
    hole = HOLES.get(hole_id)
    if hole is None:
        return False
    if cfg and hole_id in cfg:
        return bool(cfg[hole_id])
    return hole.enabled


def describe_table(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """给自检 / `--holes` 用的表格数据：逐条核对 enabled。"""
    return [{
        "id": hole.id,
        "enabled": enabled(hole.id, cfg),
        "trigger": hole.trigger,
        "target": hole.target,
    } for hole in HOLES.values()]


def _combo_reason(used: set[str], new_hole: str) -> str:
    """返回组合拒绝原因；空串表示放行。"""
    for existing in used:
        pair = frozenset({existing, new_hole})
        if len(pair) < 2:
            continue
        if pair not in ALLOWED_COMBOS:
            return (f"未登记的小洞组合：{existing} + {new_hole}。"
                    f"单个洞都安全，两个一叠可能等于全开；"
                    f"已登记的组合只有 "
                    + "、".join(sorted("/".join(sorted(k)) for k in ALLOWED_COMBOS)))
    return ""


@dataclass
class HoleState:
    """一轮里"用过哪些洞"。组合闭包需要跨调用记忆。"""
    used: set[str] = field(default_factory=set)
    last: str = ""

    def allow(self, hole_id: str, cfg: dict[str, Any] | None = None) -> str:
        """登记一次洞使用；返回空串表示放行，否则是拒绝原因。

        调用方（工具层）只负责把原因转成 ToolError 回给模型 ——
        裁决权始终在代码侧，intent 字段不能覆盖这里。
        """
        if not enabled(hole_id, cfg):
            return (f"{hole_id} 洞当前是关闭的（config.holes.{hole_id}=false）。"
                    f"这是配置期决定的边界，不能由本轮声明更改；"
                    f"如确实需要，请人工在配置里打开")
        used = self.used & COMBO_HOLES
        reason = _combo_reason(used, hole_id)
        if reason:
            return reason
        self.used.add(hole_id)
        self.last = hole_id
        return ""


def require(state: HoleState | None, hole_id: str,
            cfg: dict[str, Any] | None = None) -> str:
    """工具层入口：放行返回空串，拒绝返回原因（由调用方转成 ToolError）。"""
    if state is None:
        return ""
    return state.allow(hole_id, cfg)
