"""Local environment self-check (also shown in the web UI)."""

from __future__ import annotations

import shutil
import sys
from functools import lru_cache
from importlib.util import find_spec
from typing import Any

from .config import find_git, settings


def _version(executable: str, args: list[str]) -> str:
    import subprocess

    try:
        proc = subprocess.run([executable, *args], capture_output=True, text=True, timeout=8)
        text = (proc.stdout or proc.stderr).strip().splitlines()
        return text[0][:120] if text else "已安装"
    except (OSError, subprocess.TimeoutExpired):
        return "已安装"


@lru_cache(maxsize=1)
def check() -> dict[str, Any]:
    git_exe = find_git()
    git_ok = git_exe != "git"
    docker = shutil.which("docker")
    docker_ok = False
    if docker:
        import subprocess

        try:
            docker_ok = subprocess.run(
                [docker, "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=8
            ).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            docker_ok = False
    python = None if getattr(sys, "frozen", False) else sys.executable
    if not python:
        candidate = shutil.which("python") or shutil.which("python3")
        # WindowsApps python.exe is usually a Store stub that cannot run code.
        if candidate and "WindowsApps" not in str(candidate):
            python = candidate
    return {
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(settings.data_dir),
        "portable_data": settings.portable,
        "python_version": sys.version.split()[0],
        "git": {"available": git_ok, "version": _version(git_exe, ["--version"]) if git_ok else ""},
        "docker": {"available": docker_ok, "version": "daemon reachable" if docker_ok else "未检测到可用 Docker daemon"},
        "python": {"available": bool(python), "path": python or ""},
        "node": {"available": bool(shutil.which("node")), "version": _version("node", ["--version"]) if shutil.which("node") else ""},
        "gpp": {"available": bool(shutil.which("g++")), "version": _version("g++", ["--version"]) if shutil.which("g++") else ""},
        "websocket": {"available": find_spec("websockets") is not None or find_spec("wsproto") is not None},
    }
