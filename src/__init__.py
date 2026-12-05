"""Forgehand（锻匠）· 本地优先的多智能体编程工坊。

旧名 Agent Forge 仍作为 CLI 别名保留，避免已有脚本与钥匙串记录失效。
"""
APP_NAME = "Forgehand"
APP_NAME_ZH = "锻匠"
APP_TAGLINE = "本地优先的多智能体编程工坊"

# 打包成 exe 后没有 pyproject.toml / 安装元数据可读，版本号需要一份
# 随代码一起打进去的兜底。源码运行仍以 pyproject.toml 为准。
__version__ = "2.4.0"

