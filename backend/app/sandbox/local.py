"""Weak-isolation local runner used when Docker is unavailable."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .base import (
    SandboxResult,
    SandboxRunner,
    SandboxUnavailable,
    classify_failure,
    compare_sample,
    timed,
)


def _python_executable() -> str | None:
    if not getattr(sys, "frozen", False):
        return sys.executable
    for candidate in ("python", "python3", "py"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


class LocalRunner(SandboxRunner):
    name = "local"
    isolation = "弱隔离：临时目录 + 清空环境变量 + 超时强杀（非安全沙箱）"

    def available(self) -> bool:
        return True

    def _program(self, language: str, work: Path) -> tuple[list[str] | None, str, str]:
        lang = language.lower()
        if "python" in lang or "pypy" in lang:
            exe = _python_executable()
            if not exe:
                return None, "", "未找到外部 Python 解释器（发行版需要系统安装 Python 才能验证 Python 提交）"
            return [exe, "solution.py"], "py", ""
        if "c++" in lang or "g++" in lang or "clang" in lang:
            if not shutil.which("g++"):
                return None, "", "未找到 g++"
            return ["g++", "-std=c++17", "-O2", "-pipe", "-o", "solution", "solution.cpp"], "cpp", "solution"
        if lang.strip().startswith("c") or "gnu c" in lang:
            if not shutil.which("gcc"):
                return None, "", "未找到 gcc"
            return ["gcc", "-O2", "-pipe", "-o", "solution", "solution.c"], "c", "solution"
        if "javascript" in lang or "node" in lang:
            if not shutil.which("node"):
                return None, "", "未找到 node"
            return [shutil.which("node") or "node", "solution.js"], "js", ""
        return None, "", f"本地通道暂不支持语言：{language}"

    def _safe_env(self) -> dict[str, str]:
        return {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                "TEMP": tempfile.gettempdir(), "TMP": tempfile.gettempdir()}

    def run(
        self, source: str, language: str, samples: list[dict[str, str]], timeout: float = 5.0
    ) -> SandboxResult:
        start = time.monotonic()
        result = SandboxResult(self.name, self.isolation, total_samples=len(samples))
        with tempfile.TemporaryDirectory(prefix="codetrace-local-") as tmp:
            work = Path(tmp)
            command, ext, binary = self._program(language, work)
            if command is None:
                result.note = ext
                result.stderr = ext
                result.duration_ms = timed(start)
                return result
            filename = {"py": "solution.py", "cpp": "solution.cpp", "c": "solution.c", "js": "solution.js"}.get(ext, "solution.txt")
            (work / filename).write_text(source, encoding="utf-8", newline="")
            env = self._safe_env()
            if ext == "py":
                compile_cmd = [command[0], "-m", "py_compile", filename]
                run_cmd = command
            elif ext in {"cpp", "c"}:
                compile_cmd = command
                run_cmd = [str(work / binary)]
            else:
                compile_cmd = None
                run_cmd = command
            if compile_cmd:
                try:
                    proc = subprocess.run(
                        compile_cmd,
                        cwd=work,
                        env=env,
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=30,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    result.stderr = str(exc)
                    result.note = "编译阶段失败"
                    result.verdict_after = "CE"
                    result.duration_ms = timed(start)
                    return result
                result.compiled = proc.returncode == 0
                result.stdout += proc.stdout[-2000:]
                result.stderr += proc.stderr[-4000:]
                if proc.returncode != 0:
                    result.verdict_after = "CE"
                    result.note = "编译失败"
                    result.duration_ms = timed(start)
                    return result
            else:
                result.compiled = True
            verdicts: list[str] = []
            for idx, sample in enumerate(samples, 1):
                stdin = str(sample.get("input") or "")
                expected = str(sample.get("output") or "")
                timed_out = False
                try:
                    proc = subprocess.run(
                        run_cmd,
                        cwd=work,
                        env=env,
                        input=stdin,
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=timeout,
                    )
                    actual = proc.stdout
                    stderr = proc.stderr
                    code = proc.returncode
                except subprocess.TimeoutExpired as exc:
                    timed_out = True
                    actual = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
                    stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else str(exc.stderr or "")
                    code = None
                except OSError as exc:
                    actual, stderr, code = "", str(exc), -1
                passed = code == 0 and not timed_out and compare_sample(actual, expected)
                if passed:
                    result.passed_samples += 1
                    verdicts.append("AC")
                else:
                    verdicts.append(classify_failure(code, timed_out, stderr))
                result.samples.append(
                    {
                        "index": idx,
                        "passed": passed,
                        "verdict": verdicts[-1],
                        "stdout": actual[:1000],
                        "stderr": stderr[-1000:],
                        "expected": expected[:1000],
                    }
                )
                result.stdout += actual[-1000:]
                result.stderr += stderr[-1000:]
            if not samples:
                result.note = "没有样例；仅完成编译检查，未做完整数据验证"
                result.verdict_after = "UNVERIFIED"
            elif result.passed_samples == len(samples):
                result.verdict_after = "AC"
            else:
                priority = {"RE": 4, "TLE": 4, "CE": 3, "WA": 2, "UNKNOWN": 1}
                result.verdict_after = sorted(set(verdicts), key=lambda v: priority.get(v, 0), reverse=True)[0]
        result.duration_ms = timed(start)
        return result
