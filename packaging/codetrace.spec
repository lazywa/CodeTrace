# -*- mode: python ; coding: utf-8 -*-
"""题迹 CodeTrace · PyInstaller onedir 配置。

onedir 是主发布通道：启动快、依赖可读、便于 zip 成绿色便携版。
onefile 形态由 packaging/build.py 用命令行参数单独构建，不走本 spec。

SPECPATH 由 PyInstaller 注入，指向本文件所在目录（packaging/）。
"""

import os

spec_dir = SPECPATH  # noqa: F821  (PyInstaller 注入的全局变量)
root = os.path.dirname(spec_dir)
backend = os.path.join(root, "backend")
static_dir = os.path.join(backend, "app", "static")
icon = os.path.join(spec_dir, "codetrace.ico")
verfile = os.path.join(spec_dir, "file_version.txt")

# 这些库大量使用动态导入 / 子模块，必须显式列出，否则 onedir 下运行时报 ModuleNotFoundError。
hiddenimports = [
    "fastapi",
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "httpx",
    "websockets",
    "websockets.legacy",
    "websockets.legacy.server",
    "pydantic",
    "anyio",
    "starlette",
]

datas = [
    (static_dir, "static"),
]

exe_kwargs = dict(
    name="CodeTrace",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    # 保留控制台窗口：--check 的 JSON 输出、启动提示都要看得见。
    console=True,
    disable_windowed_traceback=False,
)
if os.path.exists(icon):
    exe_kwargs["icon"] = icon
if os.path.exists(verfile):
    exe_kwargs["version"] = verfile

a = Analysis(
    [os.path.join(backend, "launcher.py")],
    pathex=[backend],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    **exe_kwargs,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="CodeTrace",
)
