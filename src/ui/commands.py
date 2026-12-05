"""只读命令：固定小洞清单等终端输出。

从 main.py 拆出来，避免 CLI 分发文件超过 800 行；这里只做"读注册表 +
打印"，不碰任务与模型。
"""
from __future__ import annotations

from ..core import config as cfgmod
from . import terminal as ui


def print_holes() -> int:
    """打印固定小洞清单：逐条核对开关（CHG-25 的验收口径）。

    洞清单如果只写在 README 里，就没人能确认"配置看起来生效、实际没接线"。
    这里直接读注册表 + 配置覆盖，一行一个洞，开着还是关着一眼可见。
    """
    from ..core import holes as holesmod

    cfg = (cfgmod.load_config() or {}).get("holes") or {}
    ui.title("固定小洞清单")
    for row in holesmod.describe_table(cfg):
        mark = "开" if row["enabled"] else "关"
        print(f"  [{mark}] {row['id']}")
        print(f"        触发: {row['trigger']}")
        print(f"        落点: {row['target']}")
    print()
    print("  关掉某条：config.json → \"holes\": {\"NET_ENDPOINT\": false}")
    print("  组合闭包：只放行已登记的组合，其余默认拒绝")
    return 0


def diagnose_report() -> int:
    """写 diagnose.txt + 打印；打包版再弹一个提示框（没有控制台）。"""
    from ..core import desktop, runtime, selfcheck

    path = selfcheck.write()
    print(selfcheck.render())
    ui.ok(f"诊断报告: {path}")
    if runtime.is_frozen() and not runtime.has_console():
        desktop.message_box(f"诊断报告已写入：\n{path}")
    return 0
