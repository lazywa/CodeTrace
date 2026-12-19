"""Command line entry point with port fallback and environment self-check."""

from __future__ import annotations

import argparse
import json
import os
import socket
import threading
import webbrowser
from pathlib import Path
from urllib.request import urlopen

from . import envcheck
from .config import settings


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _already_running(host: str, port: int) -> bool:
    if not _port_open(host, port):
        return False
    try:
        with urlopen(f"http://{host}:{port}/api/health", timeout=1.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return bool(payload.get("ok"))
    except Exception:
        return False


def _find_port(host: str, start: int, tries: int = 20) -> int:
    for port in range(start, start + tries):
        if not _port_open(host, port):
            return port
    raise RuntimeError(f"{start}-{start + tries - 1} 端口都被占用")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="CodeTrace", description="本地优先的 OJ 提交归档与复盘工作台")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check", action="store_true", help="只检查本机环境并退出")
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="指定数据目录（便于换设备迁移；等价环境变量 CODETRACE_HOME）",
    )
    args = parser.parse_args(argv)

    if args.data_dir:
        settings.data_dir = args.data_dir.expanduser().resolve()
        os.environ["CODETRACE_HOME"] = str(settings.data_dir)

    report = envcheck.check()
    report["data_dir"] = str(settings.data_dir)
    report["portable_data"] = settings.portable
    if args.check:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["git"]["available"] else 1

    if _already_running(args.host, args.port):
        url = f"http://{args.host}:{args.port}"
        print(f"CodeTrace 已在运行：{url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0

    port = _find_port(args.host, args.port)
    if port != args.port:
        print(f"端口 {args.port} 已占用，改用 {port}")
    url = f"http://{args.host}:{port}"
    print(f"CodeTrace 启动中：{url}")
    print(f"数据目录：{settings.data_dir}{'（便携模式）' if settings.portable else ''}")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    import uvicorn

    from .main import app

    uvicorn.run(app, host=args.host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
