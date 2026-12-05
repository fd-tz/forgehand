# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['packaging\\forgehand_entry.py'],
    pathex=['.'],
    binaries=[],
    datas=[('src/prompts', 'src/prompts'), ('src/ui/assets', 'src/ui/assets'), ('src/ui/vendor', 'src/ui/vendor'), ('src/ui/samples', 'src/ui/samples'), ('src/ui/plugins', 'src/ui/plugins'), ('config.example.json', '.'), ('packaging/forgehand.ico', 'packaging')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
splash = Splash(
    'packaging\\splash.png',
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    text_size=12,
    minify_script=True,
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    splash,
    splash.binaries,
    [],
    name='Forgehand',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['packaging\\forgehand.ico'],
)
