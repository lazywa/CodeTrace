"""Sandbox interfaces and normalized results."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class SandboxUnavailable(RuntimeError):
    pass


@dataclass(slots=True)
class SandboxResult:
    runner: str
    isolation: str
    compiled: bool = False
    passed_samples: int = 0
    total_samples: int = 0
    verdict_after: str = "UNKNOWN"
    samples: list[dict[str, Any]] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.compiled and self.total_samples > 0 and self.passed_samples == self.total_samples

    @property
    def stderr_tail(self) -> str:
        return "\n".join([line for line in self.stderr.splitlines() if line.strip()][-20:])

    def to_dict(self) -> dict[str, Any]:
        return {
            "runner": self.runner,
            "isolation": self.isolation,
            "compiled": self.compiled,
            "passed_samples": self.passed_samples,
            "total_samples": self.total_samples,
            "verdict_after": self.verdict_after,
            "samples": self.samples,
            "stdout": self.stdout[-4000:],
            "stderr": self.stderr[-4000:],
            "stderr_tail": self.stderr_tail,
            "duration_ms": self.duration_ms,
            "note": self.note,
            "ok": self.ok,
        }


class SandboxRunner(ABC):
    name = "base"
    isolation = "unknown"

    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def run(self, source: str, language: str, samples: list[dict[str, str]], timeout: float = 5.0) -> SandboxResult:
        ...


def normalize_output(text: str) -> str:
    return " ".join((text or "").replace("\r\n", "\n").split())


def compare_sample(actual: str, expected: str) -> bool:
    return normalize_output(actual) == normalize_output(expected)


def classify_failure(returncode: int | None, timed_out: bool, stderr: str) -> str:
    if timed_out:
        return "TLE"
    if returncode not in (0, None):
        return "RE"
    if "error:" in stderr.lower() or "traceback" in stderr.lower():
        return "RE"
    return "WA"


def timed(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
