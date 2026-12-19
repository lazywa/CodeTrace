# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['E:/Application/CodeTrace/backend/launcher.py'],
    pathex=['E:/Application/CodeTrace/backend'],
    binaries=[],
    datas=[('E:/Application/CodeTrace/backend/app/static', 'static')],
    hiddenimports=['fastapi', 'uvicorn', 'httpx', 'websockets', 'websockets.legacy', 'pydantic', 'anyio', 'starlette'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='CodeTrace',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='E:/Application/CodeTrace/packaging/file_version.txt',
    icon=['E:/Application/CodeTrace/packaging/codetrace.ico'],
)
