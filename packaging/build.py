#!/usr/bin/env python3
"""题迹 CodeTrace 一键构建脚本（仅用标准库）。

用法见 README「打包与分发」；设计取舍见同目录 PLAN.md。

产物默认落在仓库根的 dist/：
  CodeTrace-<version>-win-x64.exe        onefile 单文件
  CodeTrace-<version>-win-x64.zip        onedir 绿色便携版
  CodeTrace-<version>/                   --publish 时同步的解压运行目录
  codetrace-extension-<version>.zip      --publish 时打的浏览器扩展包
  *.sha256                               各产物的校验和

所有打包逻辑只依赖 Python 标准库（zipfile / shutil / hashlib / subprocess / argparse）。
PyInstaller 是可选的外部构建工具，缺失时给出清晰提示而不会崩溃。
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
SPEC = ROOT / "packaging" / "codetrace.spec"
ICON = ROOT / "packaging" / "codetrace.ico"
VERSION_FILE = ROOT / "packaging" / "file_version.txt"
BACKEND = ROOT / "backend"
EXTENSION = ROOT / "extension"

DEFAULT_VERSION = "0.1.0"
HIDDEN_IMPORTS = [
    "fastapi",
    "uvicorn",
    "httpx",
    "websockets",
    "websockets.legacy",
    "pydantic",
    "anyio",
    "starlette",
]


# ---------- 基础工具 ----------
def read_version() -> str:
    """从 backend/app/config.py 读取 APP_VERSION，读不到则回退到默认值。"""
    config = BACKEND / "app" / "config.py"
    try:
        text = config.read_text(encoding="utf-8")
        match = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', text)
        if match:
            return match.group(1)
    except OSError:
        pass
    return DEFAULT_VERSION


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256(path: Path) -> Path:
    """写出 <path>.sha256，内容为 'hex  filename'。"""
    sidecar = Path(str(path) + ".sha256")
    sidecar.write_text(
        f"{sha256_file(path)}  {path.name}\n",
        encoding="utf-8",
    )
    print(f"  SHA256 -> {sidecar.name}")
    return sidecar


def ensure_icon() -> Path | None:
    """没有图标时尝试用 generate_icon.py 生成；失败则忽略图标。"""
    if ICON.exists():
        return ICON
    generator = ROOT / "packaging" / "generate_icon.py"
    if generator.exists():
        print("图标不存在，尝试生成 packaging/codetrace.ico ...")
        result = subprocess.run(
            [sys.executable, str(generator)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and ICON.exists():
            return ICON
        print("  图标生成失败，继续（不影响功能）：" + result.stderr.strip()[:200])
    return None


def write_version_file(version: str) -> Path | None:
    """生成 PyInstaller 的 Windows 版本资源描述文件。"""
    parts = [int(part) if part.isdigit() else 0 for part in re.split(r"[^\d]+", version) if part]
    while len(parts) < 4:
        parts.append(0)
    major, minor, patch, build = parts[:4]
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, {build}),
    prodvers=({major}, {minor}, {patch}, {build}),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'CodeTrace'),
        StringStruct('FileDescription', 'CodeTrace Local OJ Workbench'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'CodeTrace'),
        StringStruct('OriginalFilename', 'CodeTrace.exe'),
        StringStruct('ProductName', 'CodeTrace'),
        StringStruct('ProductVersion', '{version}'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    try:
        VERSION_FILE.write_text(content, encoding="utf-8")
        return VERSION_FILE
    except OSError as exc:
        print(f"  版本资源文件写入失败，跳过：{exc}")
        return None


# ---------- PyInstaller ----------
def pyinstaller_available() -> bool:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--version"],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0
    except OSError:
        return False


def require_pyinstaller() -> bool:
    if pyinstaller_available():
        return True
    print(
        "\n[提示] 未检测到 PyInstaller，跳过 exe 构建。\n"
        "  安装方式：python -m pip install pyinstaller\n"
        "  安装后重新运行本脚本即可；--skip-exe 可主动跳过这一步。\n"
    )
    return False


def run_pyinstaller(target: str, version: str) -> Path | None:
    """执行 PyInstaller，返回产物路径（目录或 exe）。"""
    DIST.mkdir(parents=True, exist_ok=True)
    icon = ensure_icon()
    verfile = write_version_file(version)
    base = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean"]

    if target == "onedir":
        cmd = base + [str(SPEC)]
        expected = DIST / "CodeTrace"
        label = "onedir（绿色便携版）"
    else:
        cmd = base + [
            "--onefile",
            "--name", "CodeTrace",
            "--paths", str(BACKEND),
            "--add-data", f"{BACKEND / 'app' / 'static'};static",
        ]
        for module in HIDDEN_IMPORTS:
            cmd += ["--hidden-import", module]
        if icon:
            cmd += ["--icon", str(icon)]
        if verfile:
            cmd += ["--version-file", str(verfile)]
        cmd += [str(BACKEND / "launcher.py")]
        expected = DIST / "CodeTrace.exe"
        label = "onefile（单文件版）"

    print(f"\n>>> 构建 {label}")
    print("    " + " ".join(str(c) for c in cmd))
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        print(f"   [错误] PyInstaller 构建失败（退出码 {result.returncode}），跳过该形态。")
        return None
    if not expected.exists():
        print(f"   [错误] 预期产物不存在：{expected}")
        return None
    return expected


# ---------- 打包 / 发布 ----------
def build_onefile(version: str) -> Path | None:
    produced = run_pyinstaller("onefile", version)
    if not produced:
        return None
    final = DIST / f"CodeTrace-{version}-win-x64.exe"
    shutil.copy2(produced, final)
    print(f"  产物 -> {final.name}")
    write_sha256(final)
    return final


def build_onedir(version: str) -> Path | None:
    produced = run_pyinstaller("onedir", version)
    if not produced or not produced.is_dir():
        return None
    zip_path = DIST / f"CodeTrace-{version}-win-x64.zip"
    print(f"  打包 -> {zip_path.name}")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for item in sorted(produced.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(produced))
    write_sha256(zip_path)
    return produced


def build_wheel(version: str) -> Path | None:
    """用 pip 打 pip 通道的 wheel（--no-deps 不联网）。"""
    DIST.mkdir(parents=True, exist_ok=True)
    print("\n>>> 构建 pip wheel")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", str(BACKEND), "--no-deps", "-w", str(DIST)],
        cwd=str(ROOT),
    )
    if result.returncode != 0:
        print("   [错误] wheel 构建失败，跳过。")
        return None
    wheels = sorted(DIST.glob(f"codetrace-{version}-*.whl"))
    if not wheels:
        print("   [错误] 未找到生成的 wheel 文件。")
        return None
    target = wheels[-1]
    write_sha256(target)
    return target


def publish(version: str, onedir_dir: Path | None) -> None:
    """--publish：同步解压运行目录并打扩展包。"""
    DIST.mkdir(parents=True, exist_ok=True)
    if onedir_dir and onedir_dir.is_dir():
        run_dir = DIST / f"CodeTrace-{version}"
        if run_dir.exists():
            shutil.rmtree(run_dir)
        shutil.copytree(onedir_dir, run_dir)
        print(f"\n>>> 同步运行目录 -> {run_dir.name}/")
    else:
        print("\n>>> 未找到 onedir 运行目录，跳过运行目录同步（可先 --target onedir）。")

    if EXTENSION.is_dir():
        zip_path = DIST / f"codetrace-extension-{version}.zip"
        print(f">>> 打包浏览器扩展 -> {zip_path.name}")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for item in sorted(EXTENSION.rglob("*")):
                if item.is_file():
                    archive.write(item, item.relative_to(EXTENSION))
        write_sha256(zip_path)
    else:
        print(">>> 未找到 extension/ 目录，跳过扩展包。")


# ---------- CLI ----------
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="题迹 CodeTrace 一键构建（PyInstaller → 发布目录 → zip / sha256）"
    )
    parser.add_argument(
        "--target",
        choices=["onefile", "onedir", "both"],
        default="onedir",
        help="构建形态：onedir 绿色便携 zip（默认）/ onefile 单文件 exe / both 两者都出",
    )
    parser.add_argument("--skip-exe", action="store_true", help="跳过 PyInstaller，只做 wheel / publish")
    parser.add_argument("--wheel", action="store_true", help="额外构建 pip wheel（开发者通道）")
    parser.add_argument("--publish", action="store_true", help="同步 dist/CodeTrace-<version>/ 运行目录并打扩展包")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    version = read_version()
    print(f"题迹 CodeTrace 构建脚本 · 版本 {version}")
    print(f"仓库根目录：{ROOT}")

    onedir_dir: Path | None = None
    did_build = False

    if not args.skip_exe:
        if require_pyinstaller():
            if args.target in ("onedir", "both"):
                onedir_dir = build_onedir(version)
                did_build = True
            if args.target in ("onefile", "both"):
                build_onefile(version)
                did_build = True
    else:
        print("\n--skip-exe：跳过 PyInstaller。")

    if args.wheel:
        build_wheel(version)
        did_build = True

    if args.publish:
        publish(version, onedir_dir)
        did_build = True

    if not did_build:
        print("\n没有可执行的任务。试试 --target onefile / --wheel / --publish。")

    print("\n构建结束。产物位于 dist/：")
    if DIST.exists():
        products = sorted(DIST.glob("CodeTrace*"))
        products += sorted(DIST.glob("codetrace-extension*"))
        products += sorted(DIST.glob("*.whl"))
        for path in products:
            print("  " + path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
