"""Sandbox orchestration: sample storage, runner selection and before/after comparison."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import Settings, settings
from ..models import safe_component
from .base import SandboxResult, SandboxRunner, SandboxUnavailable
from .docker import DockerRunner
from .local import LocalRunner


class SandboxService:
    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or settings
        self.cfg.ensure_dirs()
        self.docker = DockerRunner()
        self.local = LocalRunner()

    def testdata_path(self, platform: str, problem_id: str) -> Path:
        return self.cfg.testdata_dir / safe_component(platform) / f"{safe_component(problem_id)}.json"

    def load_samples(self, platform: str, problem_id: str) -> list[dict[str, str]]:
        path = self.testdata_path(platform, problem_id)
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        samples: list[dict[str, str]] = []
        if isinstance(data, dict):
            raw = data.get("samples")
            if raw is None and "inputs" in data and "outputs" in data:
                raw = [
                    {"input": i, "output": o}
                    for i, o in zip(data.get("inputs") or [], data.get("outputs") or [])
                ]
        else:
            raw = data
        if not isinstance(raw, list):
            return []
        for item in raw[:100]:
            if not isinstance(item, dict):
                continue
            samples.append(
                {
                    "input": str(item.get("input") or item.get("stdin") or ""),
                    "output": str(item.get("output") or item.get("stdout") or item.get("expected") or ""),
                }
            )
        return samples

    def save_samples(self, platform: str, problem_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        samples = self._normalize_payload(payload)
        path = self.testdata_path(platform, problem_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"samples": samples}, ensure_ascii=False, indent=2),
            encoding="utf-8",
            newline="\n",
        )
        return {"path": str(path), "count": len(samples)}

    @staticmethod
    def _normalize_payload(payload: dict[str, Any]) -> list[dict[str, str]]:
        if not isinstance(payload, dict):
            raise ValueError("样例数据必须是 JSON 对象")
        raw = payload.get("samples")
        if raw is None and "inputs" in payload and "outputs" in payload:
            raw = [
                {"input": i, "output": o}
                for i, o in zip(payload.get("inputs") or [], payload.get("outputs") or [])
            ]
        if not isinstance(raw, list) or not raw:
            raise ValueError("至少需要一组样例（字段 samples）")
        result = []
        for idx, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                raise ValueError(f"第 {idx} 组样例不是对象")
            if "input" not in item or "output" not in item:
                raise ValueError(f"第 {idx} 组样例缺少 input/output")
            result.append({"input": str(item["input"]), "output": str(item["output"])})
        return result[:100]

    def runner(self, preferred: str = "auto") -> SandboxRunner:
        if preferred == "docker":
            if not self.docker.available():
                raise SandboxUnavailable("本机没有可用的 Docker")
            return self.docker
        if preferred == "local":
            return self.local
        return self.docker if self.docker.available() else self.local

    def runner_info(self) -> dict[str, Any]:
        docker_ok = self.docker.available()
        return {
            "docker_available": docker_ok,
            "active": "docker" if docker_ok else "local",
            "isolation": self.docker.isolation if docker_ok else self.local.isolation,
            "note": "检测到 Docker，使用完整隔离" if docker_ok else "未检测到 Docker，降级为弱隔离本地通道",
        }

    def run_once(
        self, source: str, language: str, samples: list[dict[str, str]], preferred: str = "auto"
    ) -> SandboxResult:
        runner = self.runner(preferred)
        try:
            return runner.run(source, language, samples)
        except SandboxUnavailable:
            if preferred == "docker" or runner is self.local:
                raise
            return self.local.run(source, language, samples)

    def compare(
        self,
        submission,
        patched_source: str,
        preferred: str = "auto",
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        samples = self.load_samples(submission.platform, submission.problem_id)
        runner = self.runner(preferred)
        actual_runner = runner.name
        try:
            before = runner.run(submission.source_code, submission.language, samples, timeout=timeout)
        except SandboxUnavailable as exc:
            if preferred == "docker":
                return {"error": str(exc)}
            return {"error": str(exc)}
        try:
            after = runner.run(patched_source, submission.language, samples, timeout=timeout)
        except SandboxUnavailable:
            after = SandboxResult(
                runner.name,
                runner.isolation,
                note="修复后代码执行失败",
                verdict_after="ERROR",
                stderr="sandbox execution failed",
            )
        return {
            "runner": actual_runner,
            "isolation": runner.isolation,
            "runner_info": self.runner_info(),
            "sample_count": len(samples),
            "verified_full": bool(samples) and after.passed_samples == len(samples),
            "before": before.to_dict(),
            "after": after.to_dict(),
            "verdict_before": before.verdict_after,
            "verdict_after": after.verdict_after,
            "improved": after.passed_samples > before.passed_samples,
            "note": (
                "样例全部通过，但仅代表自备样例" if samples and after.ok else
                "没有样例，仅完成编译检查，未做完整数据验证" if not samples else
                "仍有样例未通过，请勿直接采纳补丁"
            ),
        }
