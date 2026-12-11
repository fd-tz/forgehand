"""配置加载与 API Key 存取。

Key 存储优先级：系统钥匙串（keyring）> 本地文件（base64 + 权限 0o600）。
绝不明文写进仓库，绝不打印到日志。
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import runtime

try:
    import keyring
except ImportError:  # keyring 是可选依赖，缺失时直接走文件降级
    keyring = None  # type: ignore[assignment]

# 打包成 exe 后 __file__ 在临时解包目录里，写配置不能写那里 ——
# 统一由 runtime 决定"可写根"与"只读资源根"。
ROOT = runtime.app_root()
CONFIG_PATH = ROOT / "config.json"
EXAMPLE_PATH = ROOT / "config.example.json"
BUNDLED_EXAMPLE_PATH = runtime.resource_path("config.example.json")
# 钥匙串服务名保留旧值：改名后继续能读到用户已经存好的 Key。
# 新装用户也可以用 FORGEHAND_<ACCOUNT>_KEY 环境变量。
KEY_SERVICE = "agent-forge"
FALLBACK_KEY_FILE = ROOT / ".key_store"
DEFAULT_CONFIG: dict[str, Any] = {
    # 模型名必须用 deepseek-flash：旧名 deepseek-chat 已于 2026-07-24 15:59 UTC 废弃，
    # 继续调用会直接失败。官方说明：legacy 名仍可能被接受但会路由到当前 Flash 模型。
    # max_output_tokens：completion 无上限是隐性成本，显式封顶 4096。
    "endpoint_profiles": {},
    "active_profile": "",
    "model": {"provider": "deepseek", "base_url": "https://api.deepseek.com",
              "model": "deepseek-flash", "timeout_seconds": 120,
              "max_output_tokens": 4096,
              # tool_choice 默认 auto：deepseek-flash 是思考模式，
              # required 会直接 HTTP 400（"Thinking mode does not support
              # this tool_choice"）。想强制调用必须先确认模型支持。
              "tool_choice": "auto",
              # 重试总退避上限。此前写在 web 下且从未被读取 —— 死配置。
              "max_total_backoff_seconds": 60},
    "role": "single",
    "workspace": "./.worktrees/task-001",
    # max_context_chars 从 60000 降到 24000：60K ≈ 20K token/次，
    # 一轮 12 步里前 9 步都在带这么重的上下文发请求。
    # 24K ≈ 8K token，配合 compact_at=0.7 提前触发。
    "context": {"externalize_threshold": 2000, "compact_at": 0.7,
                "keep_recent_turns": 4, "max_context_chars": 24000},
    "cache": {"enabled": True, "dir": "./.agent_cache", "max_dir_mb": 200},
    # per_task_tokens 100K：单任务预算。
    # 实测参考：简单任务一轮约 36K；带多文件的游戏类任务单轮就到 66K，
    # 且因上下文累积后续轮次更贵。100K 够单轮完整做完，也留出续跑空间。
    # 注意这是**每个任务**独立的预算 —— 多角色编排下 4 个子任务各有 100K，
    # 而不是 4 个角色抢同一个 100K（那样一个稍微复杂的任务就必撞墙）。
    # max_session_tokens：一次会话的总上限，防止编排失控无限烧钱；0 = 不限。
    # pricing 用于把 token 换算成钱 —— 护栏按 token 止损，但显示要说人话。
    # soft_warn_ratio：用到这个比例就提示一次，别等撞墙才知道。
    # 审查总量上限：12 片 × 8000 = 96K 字符，每片还要一次模型调用。
    # 大 diff 时不设上限会把预算烧在"读代码"上，而不是"写代码"。
    "review": {"max_chunk_chars": 8000, "max_chunks": 4, "max_total_chars": 32000},
    # R7：Tester 判定实现不过时，回炉 Coder 一轮再复验。默认关闭，避免
    # 老项目在不知情时多烧一轮；config.json 打开后最多 max_retries 次
    # （CHG-12：同一回炉链到 3 次就标 failed_hard，不再自动重开）。
    "rework": {"enabled": True, "max_attempts": 1, "max_retries": 3,
               "auto_repairs": 1, "tdd": False},
    # P4 Hook：任务前 / 后执行 .harness/hooks/pre_task.*、post_task.*
    "hooks": {"enabled": True, "timeout_seconds": 30},
    # P4 MCP：本地 stdio server，默认关闭；只允许配置里的命令。
    "mcp": {"enabled": False, "timeout_seconds": 30, "servers": {}},
    # LLM-as-a-Judge：写作/调研场景的验收器。
    # 一次调用、材料封顶 12K 字符、输出封顶 800 token —— 费用可控。
    "judge": {"enabled": True, "min_score": 0.7,
              "max_chars": 12000, "max_output_tokens": 3000},
    "budget": {"per_task_tokens": 150000, "per_call_tokens": 8000, "max_rounds": 8,
               "max_tool_steps": 12, "max_wall_minutes": 30,
               "stop_on_repeat_error": 3, "max_billed_calls": 100,
               "soft_warn_ratio": 0.8, "max_session_tokens": 600000,
               "price_prompt_per_m": 1.0, "price_completion_per_m": 2.0,
               "max_cost_yuan": 1.0},
    # 成果导出：任务 DONE 后把成果复制到桌面展示区（只读副本，工作区保持隔离）
    "export": {"enabled": True, "desktop_dir": "", "open_after_export": False},
    # ai_check：验收时内置的 AI 垃圾代码检查（ruff 抓不到的那类）
    # text_check：写作/调研场景的文字检查（重复句 / 套话密度）
    "lint": {"ai_check": True, "text_check": True},
    # max_file_chars：单文件建议上限（字符）。超过时 write_file 会在返回值里
    # 提示模型拆分 —— 不拒绝（内容已经生成了，拒绝等于白花 token），
    # 但下一步它就会自己拆。实测一个 13720 字符的文件能把 100K 预算
    # 一步打穿，所以这条是"省预算"而不只是"代码整洁"。
    "sandbox": {"cpu_seconds": 30, "memory_mb": 512, "max_processes": 64,
                "timeout_seconds": 30, "network": False,
                "max_file_chars": 6000},
    "git": {"auto_commit": False, "auto_push": False},
    # 单一写者：P1 串行，同一时刻只允许一个角色持有写权限。
    "writer": {"single_writer": True, "token_timeout_seconds": 600},
    # 日志：结构化 JSONL 落盘 + 终端摘要。与审计日志分开 ——
    # 审计记"工具做了什么"（排障用），日志记"这一轮发生了什么"（复盘用）。
    "logging": {"enabled": True, "dir": "./.agent_logs", "level": "INFO",
                "visualize": True, "max_days": 14},
    # 固定小洞（CHG-25）：每个例外可单独关，出问题时关一个口子就行，
    # 不用回滚整条权限逻辑。表本身在 src/core/holes.py，这里是覆盖开关。
    "holes": {"ASSETS_WRITE": True, "ENV_PREFIX": True,
              "EXT_RETRIEVE": True, "PY_INLINE": False,
              "INLINE_COMPLETION": False},
    # ui：Web 工作台。desktop_notifications 用系统原生弹窗提醒硬止损。
    # window：独立窗口形态 —— auto / webview / app / browser（见 core/desktop.py）。
    # 打包成 exe 后默认走 WebView2，不再依赖浏览器。
    "ui": {"desktop_notifications": True, "window": "auto",
           "width": 1440, "height": 900, "welcome_seen": False},
    "autopilot": {"hours": 8, "max_tasks": 20},
    # runtime.python：打包版跑验收命令要用的解释器绝对路径。
    # 留空时自动找：项目 .venv → PATH → py 启动器。
    "runtime": {"python": ""},
    "web": {"enabled": True, "count": 10, "need_content": False,
            # 10 → 4：DeepSeek 服务端稳定，真出错时 10 次退避累加要几分钟，
            # 用户只会看到"一直在转"。4 次足够覆盖偶发故障，
            # 且配合 max_total_backoff_seconds 封顶。
            "timeout_seconds": 60, "max_retries": 4,
            "search_qps": 100, "fetch_qps": 25, "per_domain_qps": 2},
}


# 需要随版本升级的配置项。键 → (旧值判定, 说明)
# 为什么要有这张表：改 DEFAULT_CONFIG 对**已存在的 config.json 无效** ——
# 加载时是 config.json 覆盖默认值，所以老用户永远拿到旧值。
# 真实发生过：默认值从 50K 提到 500K，用户本地仍是 50K，
# 任务跑到 66K 撞墙，报的却是"上限 50000"，完全看不出是新还是旧。
MIGRATIONS: dict[str, tuple[int, str]] = {
    "budget.per_task_tokens": (150000, "单任务预算"),
}

# 精确匹配旧默认值才迁移（防止把用户自己调过的值改掉）。
# 为什么这两个值需要"降"：它们不是预算，而是**开销**旋钮 ——
# 旧的 60K/0.6/6 会让每次请求带约 20K token，新默认是 24K/0.7/4。
# 只认"恰好等于旧默认值"的配置，用户显式改过的保持不动。
EXACT_MIGRATIONS: dict[str, tuple[Any, Any, str]] = {
    "context.max_context_chars": (60000, 24000, "上下文压缩阈值"),
    "context.compact_at": (0.6, 0.7, "压缩触发比例"),
    "context.keep_recent_turns": (6, 4, "保留最近轮数"),
}


def _get_path(data: dict[str, Any], dotted: str) -> Any:
    node = data
    for part in dotted.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _fill_missing(raw: dict[str, Any], defaults: dict[str, Any],
                  prefix: str = "") -> list[str]:
    """把默认配置里新增、而用户 config.json 里没有的键补上（CHG-07）。

    为什么需要：`load_config` 用 deep_merge 补默认值只影响**运行时**，
    用户手里的 config.json 仍是旧的一份 —— 他打开文件看不到新键，
    `--init` 逐键比对也对不上，更没法发现"这个开关原来是有的"。
    这里只补**缺失**的键，绝不覆盖已有值（用户改过的一律尊重）。

    返回补齐的键名（点号路径），供 --init/自检展示。
    """
    changed: list[str] = []
    for key, value in defaults.items():
        dotted = f"{prefix}{key}"
        if key not in raw:
            raw[key] = json.loads(json.dumps(value))
            changed.append(dotted)
        elif isinstance(value, dict) and isinstance(raw.get(key), dict):
            changed.extend(_fill_missing(raw[key], value, dotted + "."))
    return changed


def upgrade_config(path: Path | None = None) -> list[str]:
    """把明显过期的旧配置值升到当前默认；返回改动说明（无改动则空列表）。

    只升"比默认值更小"的情况 —— 用户手动调大的要尊重，
    那是他基于自己预算做的决定。
    """
    target = path or CONFIG_PATH
    if not target.is_file():
        return []
    raw = json.loads(target.read_text(encoding="utf-8"))
    changed: list[str] = []
    for dotted, (floor, label) in MIGRATIONS.items():
        current = _get_path(raw, dotted)
        if isinstance(current, int) and current < floor:
            parts = dotted.split(".")
            node = raw
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = floor
            changed.append(f"{label} {current} → {floor}")

    # 精确匹配旧默认值的迁移：旧 config.json 里 context 的 60K/0.6/6
    # 会通过 deep_merge 覆盖新默认值，于是 24K/0.7/4 对老用户完全不生效。
    for dotted, (old, new, label) in EXACT_MIGRATIONS.items():
        current = _get_path(raw, dotted)
        if current == old:
            parts = dotted.split(".")
            node = raw
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = new
            changed.append(f"{label} {current} → {new}")

    # 旧的固定节流值（3 秒/次）会白白拖慢 12 步流程约 36 秒。
    # 实测结论是"失败才退避"就够了，所以历史值统一降到自适应默认值。
    interval = _get_path(raw, "model.min_call_interval")
    if isinstance(interval, (int, float)) and interval >= 1.0:
        raw.setdefault("model", {})["min_call_interval"] = 0.0
        changed.append(f"请求间隔 {interval}s → 0s（改为失败才退避）")
    if changed:
        target.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    return changed


def fill_missing_defaults(path: Path | None = None) -> list[str]:
    """CHG-07：把默认配置里新增、而老用户 config.json 里没有的键补进去。

    与 `upgrade_config` 分开，是因为两者语义不同：
    upgrade_config 是"值过期了要升"，会打印每条改动；
    这里只是"文件不全，补齐"，用户没改过任何东西，不需要逐条刷屏。
    """
    target = path or CONFIG_PATH
    if not target.is_file():
        return []
    raw = json.loads(target.read_text(encoding="utf-8"))
    added = _fill_missing(raw, DEFAULT_CONFIG)
    if added:
        target.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    return added


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """用 override 覆盖 base，嵌套字典逐层合并，不整体替换。"""
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path | None = None) -> dict[str, Any]:
    """读取配置；文件缺失时退回默认值（不抛异常，保证 CLI 能启动）。"""
    target = path or CONFIG_PATH
    if not target.is_file():
        return json.loads(json.dumps(DEFAULT_CONFIG))
    raw = json.loads(target.read_text(encoding="utf-8"))
    return _deep_merge(DEFAULT_CONFIG, raw)


def init_config() -> Path:
    """从模板生成 config.json；已存在则不动，返回路径。

    打包版里 exe 同级目录可能没有 config.example.json（用户只拷了 exe），
    这时从随包资源里取 —— 否则 `--init` 会抛 FileNotFoundError。
    """
    if CONFIG_PATH.is_file():
        return CONFIG_PATH
    source = EXAMPLE_PATH if EXAMPLE_PATH.is_file() else BUNDLED_EXAMPLE_PATH
    CONFIG_PATH.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return CONFIG_PATH


def _dpapi(data: bytes, protect: bool) -> bytes:
    """用 Windows DPAPI 加/解密（当前用户作用域）。

    keyring 不可用时，旧实现把 Key base64 后写盘，等同于明文。DPAPI 让
    同一台机器的其他用户无法直接还原；同一用户下的恶意进程仍可调用
    CryptUnprotectData，这是 Windows 用户级密钥存储的边界，文档不能假装
    它是硬件保管库。
    """
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(raw: bytes):
        buf = ctypes.create_string_buffer(raw)
        return DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR,
                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    fn.restype = wintypes.BOOL
    src = blob(data)
    dst = DATA_BLOB()
    if protect:
        ok = fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst))
    else:
        ok = fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst))
    if not ok:
        raise OSError(ctypes.get_last_error(), "DPAPI 调用失败")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def set_api_key(key: str, account: str = "deepseek") -> str:
    """写入 Key，返回实际使用的存储方式（keyring 或 file）。"""
    if keyring is not None:
        try:
            keyring.set_password(KEY_SERVICE, account, key)
            return "keyring"
        except Exception:
            pass  # 无可用钥匙串后端时降级，原因在下面统一说明
    if os.name == "nt":
        raw = _dpapi(key.encode("utf-8"), True)
        encoded = "dpapi:" + base64.b64encode(raw).decode("ascii")
    else:
        encoded = "plain:" + base64.b64encode(key.encode("utf-8")).decode("ascii")
    FALLBACK_KEY_FILE.write_text(encoded, encoding="utf-8")
    if os.name == "posix":
        os.chmod(FALLBACK_KEY_FILE, 0o600)
    # Windows 上 chmod 只影响"只读"标志位，起不到保护作用；
    # 那里依赖用户目录本身的 ACL，所以不做无效操作，以免给出虚假的安全感。
    return "file"


def get_api_key(account: str = "deepseek") -> str:
    """读取 Key。环境变量优先（便于 CI 与测试），其次 keyring，最后文件。"""
    env_name = f"FORGEHAND_{account.upper()}_KEY"
    legacy_env = f"AGENTFORGE_{account.upper()}_KEY"
    from_env = os.environ.get(env_name) or os.environ.get(legacy_env)
    if from_env:
        return from_env

    if keyring is not None:
        try:
            stored = keyring.get_password(KEY_SERVICE, account)
            if stored:
                return stored
        except Exception:
            pass

    if FALLBACK_KEY_FILE.is_file():
        stored = FALLBACK_KEY_FILE.read_text(encoding="utf-8").strip()
        if stored.startswith("dpapi:"):
            raw = base64.b64decode(stored[6:])
            return _dpapi(raw, False).decode("utf-8")
        if stored.startswith("plain:"):
            return base64.b64decode(stored[6:]).decode("utf-8")
        # 兼容旧版无前缀的 base64 文件
        return base64.b64decode(stored).decode("utf-8")

    raise RuntimeError(
        f"未找到 API Key。请执行：python -m src.main --set-key <你的Key>\n"
        f"或设置环境变量 {env_name}"
    )


def redact(text: str, key: str) -> str:
    """把文本中出现的 Key 抹掉，防止日志与审计文件泄漏密钥。"""
    return text.replace(key, "***REDACTED***") if key else text


def check_platform() -> None:
    """平台闸门：Windows 允许降级运行，其它平台直接拒绝。

    与 sandbox.check_platform() 保持一致 —— 两处口径必须相同，
    否则会出现"配置说能用、沙箱说不能用"的割裂。
    """
    if sys.platform not in ("linux", "darwin", "win32"):
        raise RuntimeError(
            f"不支持的平台: {sys.platform}。目前支持 Windows（沙箱降级）、Linux / macOS（完整）。"
        )


def save_config(config: dict[str, Any], root: Path | None = None) -> Path:
    """把内存配置写回 config.json。

    root 给出时写该工作区根（测试/临时实例不会污染仓库 config.json）。
    """
    target = (Path(root) / "config.json") if root is not None else CONFIG_PATH
    target.write_text(json.dumps(config, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    return target


def save_endpoint_profile(config: dict[str, Any], name: str,
                          base_url: str, model: str) -> None:
    """PLG-03：命名端点 Profile，只存不启用。"""
    profiles = dict(config.get("endpoint_profiles") or {})
    profiles[str(name)] = {"base_url": str(base_url), "model": str(model)}
    config["endpoint_profiles"] = profiles


def apply_endpoint_profile(config: dict[str, Any], name: str) -> None:
    """启用 Profile：只换 base_url/model，核心零分支。"""
    profiles = config.get("endpoint_profiles") or {}
    if name not in profiles:
        raise ValueError(f"Profile 不存在: {name}")
    profile = profiles[name]
    if profile.get("base_url"):
        config["model"]["base_url"] = profile["base_url"]
    if profile.get("model"):
        config["model"]["model"] = profile["model"]
    config["active_profile"] = name
