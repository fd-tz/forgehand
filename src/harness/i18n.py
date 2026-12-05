"""界面语言：7 种内置语言 + 插件语言包。

内置语言是主包资源，不依赖任何外部文件；插件语言包放在
`src/ui/plugins/<插件>/locales/<code>.json` 或 `.harness/locales/<code>.json`，
形状为 `{"code": "it", "name": "Italiano", "messages": {...}}`。
主包只读这些 JSON，不执行插件代码，也不预装第三方语言。
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_LANG = "zh-CN"
AUTO = "auto"

def system_language() -> str:
    """跟随系统：Windows 优先取系统 UI 语言，其它平台退回 locale。"""
    try:
        if __import__("sys").platform == "win32":
            import ctypes

            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            primary = int(langid) & 0x3FF
            mapping = {0x04: "zh-CN", 0x11: "ja", 0x12: "ko",
                       0x0C: "fr", 0x07: "de", 0x0A: "es", 0x09: "en"}
            if primary in mapping:
                return mapping[primary]
    except Exception:
        pass
    try:
        import locale as _locale

        code = (_locale.getlocale()[0] or "").lower()
        for prefix, target in (("zh", "zh-CN"), ("ja", "ja"), ("ko", "ko"),
                               ("es", "es"), ("fr", "fr"), ("de", "de"),
                               ("en", "en")):
            if code.startswith(prefix):
                return target
    except Exception:
        pass
    return DEFAULT_LANG


LOCALES: dict[str, dict] = {
    "zh-CN": {
        "name": "简体中文",
        "messages": {
            "app.title": "锻匠",
            "project.path": "项目路径（可点「选择文件夹」）",
            "project.open": "打开",
            "pick.folder": "选择文件夹…",
            "pause": "暂停",
            "continue": "继续",
            "stop": "停止",
            "more": "更多",
            "run.all": "连续跑",
            "new.window": "新窗口",
            "side": "侧栏",
            "logs": "日志",
            "fullscreen": "全屏",
            "help": "使用说明",
            "refresh": "刷新",
            "samples": "样例作品",
            "tasks": "任务",
            "current.project": "当前项目",
            "model": "对话模型",
            "provider": "服务商",
            "model.name": "模型名",
            "base.url": "接口地址",
            "save": "保存",
            "language": "界面语言",
            "api.key": "API Key",
            "message": "输入任务，回车开始",
            "start": "开始",
        },
    },
    "en": {
        "name": "English",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "Project path (or choose a folder)",
            "project.open": "Open",
            "pick.folder": "Choose folder…",
            "pause": "Pause",
            "continue": "Continue",
            "stop": "Stop",
            "more": "More",
            "run.all": "Run all",
            "new.window": "New window",
            "side": "Sidebar",
            "logs": "Logs",
            "fullscreen": "Fullscreen",
            "help": "Guide",
            "refresh": "Refresh",
            "samples": "Samples",
            "tasks": "Tasks",
            "current.project": "Current project",
            "model": "Chat model",
            "provider": "Provider",
            "model.name": "Model",
            "base.url": "Base URL",
            "save": "Save",
            "language": "Language",
            "api.key": "API Key",
            "message": "Type a task and press Enter",
            "start": "Start",
        },
    },
    "ja": {
        "name": "日本語",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "プロジェクトパス（フォルダ選択可）",
            "project.open": "開く",
            "pick.folder": "フォルダを選択…",
            "pause": "一時停止",
            "continue": "続行",
            "stop": "停止",
            "more": "その他",
            "run.all": "連続実行",
            "new.window": "新しいウィンドウ",
            "side": "サイドバー",
            "logs": "ログ",
            "fullscreen": "全画面",
            "help": "使い方",
            "refresh": "更新",
            "samples": "サンプル",
            "tasks": "タスク",
            "current.project": "現在のプロジェクト",
            "model": "対話モデル",
            "provider": "プロバイダー",
            "model.name": "モデル名",
            "base.url": "API アドレス",
            "save": "保存",
            "language": "言語",
            "api.key": "API Key",
            "message": "タスクを入力して Enter",
            "start": "開始",
        },
    },
    "ko": {
        "name": "한국어",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "프로젝트 경로(폴더 선택 가능)",
            "project.open": "열기",
            "pick.folder": "폴더 선택…",
            "pause": "일시정지",
            "continue": "계속",
            "stop": "중지",
            "more": "더보기",
            "run.all": "연속 실행",
            "new.window": "새 창",
            "side": "사이드바",
            "logs": "로그",
            "fullscreen": "전체 화면",
            "help": "사용 안내",
            "refresh": "새로고침",
            "samples": "샘플",
            "tasks": "작업",
            "current.project": "현재 프로젝트",
            "model": "대화 모델",
            "provider": "제공자",
            "model.name": "모델 이름",
            "base.url": "API 주소",
            "save": "저장",
            "language": "언어",
            "api.key": "API Key",
            "message": "작업을 입력하고 Enter",
            "start": "시작",
        },
    },
    "es": {
        "name": "Español",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "Ruta del proyecto (o elige una carpeta)",
            "project.open": "Abrir",
            "pick.folder": "Elegir carpeta…",
            "pause": "Pausar",
            "continue": "Continuar",
            "stop": "Detener",
            "more": "Más",
            "run.all": "Ejecutar todo",
            "new.window": "Nueva ventana",
            "side": "Barra lateral",
            "logs": "Registros",
            "fullscreen": "Pantalla completa",
            "help": "Guía",
            "refresh": "Actualizar",
            "samples": "Ejemplos",
            "tasks": "Tareas",
            "current.project": "Proyecto actual",
            "model": "Modelo de chat",
            "provider": "Proveedor",
            "model.name": "Modelo",
            "base.url": "URL base",
            "save": "Guardar",
            "language": "Idioma",
            "api.key": "API Key",
            "message": "Escribe una tarea y pulsa Enter",
            "start": "Iniciar",
        },
    },
    "fr": {
        "name": "Français",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "Chemin du projet (ou choisir un dossier)",
            "project.open": "Ouvrir",
            "pick.folder": "Choisir un dossier…",
            "pause": "Pause",
            "continue": "Continuer",
            "stop": "Arrêter",
            "more": "Plus",
            "run.all": "Tout exécuter",
            "new.window": "Nouvelle fenêtre",
            "side": "Barre latérale",
            "logs": "Journaux",
            "fullscreen": "Plein écran",
            "help": "Guide",
            "refresh": "Actualiser",
            "samples": "Exemples",
            "tasks": "Tâches",
            "current.project": "Projet actuel",
            "model": "Modèle de chat",
            "provider": "Fournisseur",
            "model.name": "Modèle",
            "base.url": "URL de base",
            "save": "Enregistrer",
            "language": "Langue",
            "api.key": "API Key",
            "message": "Saisissez une tâche et appuyez sur Entrée",
            "start": "Démarrer",
        },
    },
    "de": {
        "name": "Deutsch",
        "messages": {
            "app.title": "Forgehand",
            "project.path": "Projektpfad (oder Ordner wählen)",
            "project.open": "Öffnen",
            "pick.folder": "Ordner wählen…",
            "pause": "Pause",
            "continue": "Weiter",
            "stop": "Stopp",
            "more": "Mehr",
            "run.all": "Alles ausführen",
            "new.window": "Neues Fenster",
            "side": "Seitenleiste",
            "logs": "Protokolle",
            "fullscreen": "Vollbild",
            "help": "Anleitung",
            "refresh": "Aktualisieren",
            "samples": "Beispiele",
            "tasks": "Aufgaben",
            "current.project": "Aktuelles Projekt",
            "model": "Chat-Modell",
            "provider": "Anbieter",
            "model.name": "Modell",
            "base.url": "Basis-URL",
            "save": "Speichern",
            "language": "Sprache",
            "api.key": "API Key",
            "message": "Aufgabe eingeben und Enter drücken",
            "start": "Start",
        },
    },
}


def plugin_locale_dirs(root: Path) -> list[Path]:
    dirs = [Path(root) / ".harness" / "locales"]
    plugins = Path(root) / "src" / "ui" / "plugins"
    if plugins.is_dir():
        dirs += [p / "locales" for p in sorted(plugins.iterdir()) if p.is_dir()]
    return dirs


def load_plugin_locales(root: Path) -> dict[str, dict]:
    """扫描插件语言包；同 code 后加载覆盖内置（但仍必须带 name/messages）。"""
    found: dict[str, dict] = {}
    for directory in plugin_locale_dirs(root):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            code = str(data.get("code") or path.stem).strip()
            name = str(data.get("name") or code).strip()
            messages = data.get("messages")
            if not code or not isinstance(messages, dict):
                continue
            found[code] = {"name": name, "messages": {str(k): str(v) for k, v in messages.items()}}
    return found


def catalog(root: Path, current: str = "") -> dict:
    plugins = load_plugin_locales(root)
    locales = {code: data["name"] for code, data in LOCALES.items()}
    locales.update({code: data["name"] for code, data in plugins.items()})
    mode = current if current in ("", AUTO) else current
    if mode in ("", AUTO):
        code = system_language()
        if code not in locales:
            code = DEFAULT_LANG
    else:
        code = mode if mode in locales else DEFAULT_LANG
    if code in LOCALES:
        messages = dict(LOCALES[code]["messages"])
    else:
        messages = dict(LOCALES[DEFAULT_LANG]["messages"])
        messages.update(plugins[code]["messages"])
    messages.setdefault("language.auto", "跟随系统")
    if code != "zh-CN":
        auto_label = {"en": "Follow system", "ja": "システム設定に従う",
                      "ko": "시스템 설정 따르기", "es": "Seguir el sistema",
                      "fr": "Suivre le système", "de": "Systemeinstellung folgen"}.get(code, "Follow system")
    else:
        auto_label = "跟随系统"
    locales = {"auto": auto_label, **locales}
    return {"current": AUTO if mode in ("", AUTO) else code,
            "effective": code, "locales": locales, "messages": messages}


def merged_messages(root: Path, code: str) -> dict:
    if code in ("", AUTO):
        code = system_language()
    if code in LOCALES:
        messages = dict(LOCALES[DEFAULT_LANG]["messages"])
        messages.update(LOCALES[code]["messages"])
        return messages
    plugin = load_plugin_locales(root).get(code)
    messages = dict(LOCALES[DEFAULT_LANG]["messages"])
    if plugin:
        messages.update(plugin["messages"])
    return messages
