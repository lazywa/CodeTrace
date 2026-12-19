"""Docker runner: non-root, network disabled, read-only rootfs, hard resource limits."""

from __future__ import annotations

import os
import shutil
import subprocess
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

_IMAGES = {
    "py": "python:3.11-alpine",
    "cpp": "gcc:14",
    "c": "gcc:14",
    "js": "node:20-alpine",
}


class DockerRunner(SandboxRunner):
    name = "docker"
    isolation = "强隔离：非 root + --network=none + 只读根文件系统 + tmpfs + CPU/内存/进程数限制 + cap-drop"

    def __init__(self, cache_seconds: float = 30.0):
        self._cache_seconds = cache_seconds
        self._cached: bool | None = None
        self._cached_at = 0.0

    def available(self) -> bool:
        now = time.monotonic()
        if self._cached is not None and now - self._cached_at < self._cache_seconds:
            return self._cached
        exe = shutil.which("docker")
        if not exe:
            self._cached, self._cached_at = False, now
            return False
        try:
            proc = subprocess.run([exe, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            self._cached, self._cached_at = False, time.monotonic()
            return False
        self._cached, self._cached_at = proc.returncode == 0, time.monotonic()
        return self._cached

    @staticmethod
    def _kind(language: str) -> tuple[str, str]:
        lang = language.lower()
        if "python" in lang or "pypy" in lang:
            return "py", "solution.py"
        if "c++" in lang or "g++" in lang or "clang" in lang:
            return "cpp", "solution.cpp"
        if lang.strip().startswith("c") or "gnu c" in lang:
            return "c", "solution.c"
        if "javascript" in lang or "node" in lang:
            return "js", "solution.js"
        raise SandboxUnavailable(f"Docker 通道暂不支持语言：{language}")

    def _script(self, kind: str, count: int, timeout: float) -> str:
        if kind == "py":
            compile_line = "python3 -m py_compile solution.py > compile.out 2> compile.err"
            run_line = f"timeout {timeout} python3 solution.py"
        elif kind in {"cpp", "c"}:
            compiler = "g++ -std=c++17 -O2 -pipe" if kind == "cpp" else "gcc -O2 -pipe"
            src = "solution.cpp" if kind == "cpp" else "solution.c"
            compile_line = f"{compiler} -o solution {src} > compile.out 2> compile.err"
            run_line = f"timeout {timeout} ./solution"
        else:
            compile_line = "node --check solution.js > compile.out 2> compile.err"
            run_line = f"timeout {timeout} node solution.js"
        return f"""#!/bin/sh
set -u
cd /work
{compile_line}
echo $? > compile.status
if [ "$(cat compile.status)" != "0" ]; then exit 0; fi
i=1
while [ $i -le {count} ]; do
  {run_line} < in_$i.txt > out_$i.txt 2> err_$i.txt
  echo $? > status_$i.txt
  i=$((i + 1))
done
"""

    def run(
        self, source: str, language: str, samples: list[dict[str, str]], timeout: float = 5.0
    ) -> SandboxResult:
        start = time.monotonic()
        result = SandboxResult(self.name, self.isolation, total_samples=len(samples))
        if not self.available():
            raise SandboxUnavailable("Docker 不可用")
        kind, filename = self._kind(language)
        with tempfile.TemporaryDirectory(prefix="codetrace-docker-") as tmp:
            work = Path(tmp)
            (work / filename).write_text(source, encoding="utf-8", newline="")
            for idx, sample in enumerate(samples, 1):
                (work / f"in_{idx}.txt").write_text(str(sample.get("input") or ""), encoding="utf-8")
            (work / "run.sh").write_text(self._script(kind, len(samples), timeout), encoding="utf-8", newline="\n")
            try:
                work.chmod(0o777)
            except OSError:
                pass
            command = [
                shutil.which("docker") or "docker",
                "run",
                "--rm",
                "--network=none",
                "--read-only",
                "--user=65534:65534",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
                "--cpus=0.5",
                "--memory=256m",
                "--pids-limit=64",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--workdir=/work",
                "-v",
                f"{work}:/work:rw",
            ]
            seccomp = Path(__file__).resolve().parents[3] / "packaging" / "seccomp.json"
            if seccomp.exists():
                command += ["--security-opt", f"seccomp={seccomp}"]
            command += [_IMAGES[kind], "sh", "run.sh"]
            try:
                proc = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=max(90, timeout * (len(samples) + 2) + 30),
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SandboxUnavailable(f"Docker 执行失败或超时：{exc}") from exc
            result.stdout = proc.stdout[-4000:]
            result.stderr = (proc.stderr or "")[-4000:]
            compile_status = (work / "compile.status").read_text(encoding="utf-8", errors="replace").strip() if (work / "compile.status").exists() else "1"
            result.compiled = compile_status == "0"
            result.stderr += (work / "compile.err").read_text(encoding="utf-8", errors="replace")[-4000:] if (work / "compile.err").exists() else ""
            if not result.compiled:
                result.verdict_after = "CE"
                result.note = "容器内编译失败"
                result.duration_ms = timed(start)
                return result
            verdicts: list[str] = []
            for idx, sample in enumerate(samples, 1):
                status_path = work / f"status_{idx}.txt"
                out_path = work / f"out_{idx}.txt"
                err_path = work / f"err_{idx}.txt"
                code_text = status_path.read_text(encoding="utf-8", errors="replace").strip() if status_path.exists() else "1"
                code = int(code_text) if code_text.lstrip("-").isdigit() else -1
                actual = out_path.read_text(encoding="utf-8", errors="replace") if out_path.exists() else ""
                stderr = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
                passed = code == 0 and compare_sample(actual, str(sample.get("output") or ""))
                verdicts.append("AC" if passed else classify_failure(code, False, stderr))
                if passed:
                    result.passed_samples += 1
                result.samples.append(
                    {
                        "index": idx,
                        "passed": passed,
                        "verdict": verdicts[-1],
                        "stdout": actual[:1000],
                        "stderr": stderr[-1000:],
                        "expected": str(sample.get("output") or "")[:1000],
                    }
                )
                result.stderr += stderr[-1000:]
            if not samples:
                result.note = "没有样例；仅完成容器内编译检查，未做完整数据验证"
                result.verdict_after = "UNVERIFIED"
            elif result.passed_samples == len(samples):
                result.verdict_after = "AC"
            else:
                priority = {"RE": 4, "TLE": 4, "CE": 3, "WA": 2, "UNKNOWN": 1}
                result.verdict_after = sorted(set(verdicts), key=lambda v: priority.get(v, 0), reverse=True)[0]
        result.duration_ms = timed(start)
        return result
