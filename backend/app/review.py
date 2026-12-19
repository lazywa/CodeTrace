"""Review workflow: analyze → patch → sandbox → apply, all reversible."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .analysis.cluster import analyze as cluster_analyze
from .analysis.patch import PatchError, validate_patch
from .analysis.providers import generate_proposal
from .analysis.suspect import scan_suspects
from .db import IndexDB
from .gitstore import GitStoreError
from .models import Submission
from .service import CodeTraceService


def mask_key(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "…" + value[-4:]


class ReviewService:
    def __init__(self, svc: CodeTraceService):
        self.svc = svc
        self.db: IndexDB = svc.db
        self.store = svc.store

    def _submission(self, submission_id: str) -> Submission:
        submission = self.db.get(submission_id)
        if not submission:
            raise KeyError(f"提交不存在：{submission_id}")
        if not submission.source_code.strip():
            raise ValueError("该提交没有源码，无法复盘；请用带源码的同步或手动导入")
        return submission

    def settings_view(self) -> dict[str, Any]:
        stored = self.db.get_settings()
        return {
            "provider": stored.get("llm_provider") or "openai",
            "base_url": stored.get("llm_base_url") or "",
            "model": stored.get("llm_model") or "",
            "api_key_masked": mask_key(stored.get("llm_api_key") or ""),
            "configured": bool(stored.get("llm_model")),
        }

    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        mapping = {
            "provider": "llm_provider",
            "base_url": "llm_base_url",
            "model": "llm_model",
            "api_key": "llm_api_key",
            "max_tokens": "llm_max_tokens",
        }
        for key, column in mapping.items():
            if key in payload:
                value = str(payload[key] or "").strip()
                # A masked key returned by the UI must not overwrite the real one.
                if key == "api_key" and "…" in value:
                    continue
                self.db.set_setting(column, value)
        return self.settings_view()

    def state(self, submission_id: str) -> dict[str, Any]:
        submission = self._submission(submission_id)
        analysis = self.db.latest_analysis(submission_id) or {}
        samples = self.svc.sandbox.load_samples(submission.platform, submission.problem_id)
        return {
            "submission": submission.to_dict(),
            "analysis": analysis,
            "samples": {"count": len(samples), "path": str(self.svc.sandbox.testdata_path(submission.platform, submission.problem_id))},
            "sandbox": self.svc.sandbox.runner_info(),
            "settings": self.settings_view(),
            "can_export": bool(analysis),
        }

    def analyze(self, submission_id: str) -> dict[str, Any]:
        submission = self._submission(submission_id)
        previous = self.db.latest_analysis(submission_id) or {}
        stderr = ((previous.get("sandbox_result") or {}).get("before") or {}).get("stderr_tail", "")
        result = cluster_analyze(self.db, submission)
        result["suspect_result"] = scan_suspects(submission, stderr=stderr)
        result["kind"] = "full"
        analysis_id = self.db.add_analysis(submission_id, "full", result)
        result["analysis_id"] = analysis_id
        return result

    async def patch(self, submission_id: str, provider: str = "history") -> dict[str, Any]:
        submission = self._submission(submission_id)
        analysis = self.db.latest_analysis(submission_id)
        if not analysis:
            analysis = self.analyze(submission_id)
        proposal = await generate_proposal(
            submission, analysis, self.db, provider, stderr=self._stderr_of(analysis)
        )
        error = ""
        try:
            validated = validate_patch(submission.source_code, proposal.patch, submission.language)
        except PatchError as exc:
            if not proposal.fallback:
                raise ValueError(f"补丁预验证失败：{exc}；可尝试手动 search/replace 或调整提示词") from exc
            try:
                validated = validate_patch(submission.source_code, proposal.fallback, submission.language)
            except PatchError as fallback_exc:
                raise ValueError(
                    f"unified diff 验证失败（{exc}）；search/replace 备选也失败（{fallback_exc}）"
                ) from fallback_exc
            proposal.patch = proposal.fallback
            proposal.meta["fallback_used"] = True
            error = "unified diff 未通过，已回退到 search/replace 补丁"
        analysis["patch_result"] = {
            "provider": proposal.provider,
            "model": proposal.model,
            "patch": validated.patch,
            "format": validated.fmt,
            "patched_source": validated.patched_source,
            "warnings": validated.warnings,
            "meta": proposal.meta,
            "validated": True,
            "error": error,
            "patch_applied": False,
            "fix_commit": None,
        }
        self.db.update_analysis(int(analysis["analysis_id"]), analysis)
        return {
            "provider": proposal.provider,
            "model": proposal.model,
            "format": validated.fmt,
            "patch": validated.patch,
            "warnings": validated.warnings,
            "meta": proposal.meta,
            "error": error,
            "analysis_id": analysis["analysis_id"],
        }

    def _stderr_of(self, analysis: dict[str, Any]) -> str:
        sandbox = analysis.get("sandbox_result") or {}
        return str(((sandbox.get("before") or {}).get("stderr_tail")) or "")

    def sandbox(self, submission_id: str, preferred: str = "auto") -> dict[str, Any]:
        submission = self._submission(submission_id)
        analysis = self.db.latest_analysis(submission_id)
        if not analysis:
            raise ValueError("请先生成分析")
        patch = (analysis.get("patch_result") or {}).get("patched_source")
        if not patch:
            raise ValueError("请先生成并通过补丁预验证")
        result = self.svc.sandbox.compare(submission, patch, preferred=preferred)
        if "error" not in result:
            # Feed runtime stderr back into later AI analysis rounds.
            suspect = analysis.setdefault("suspect_result", {})
            suspect["stderr_context"] = result.get("before", {}).get("stderr_tail", "").splitlines()[-20:]
        analysis["sandbox_result"] = result
        self.db.update_analysis(int(analysis["analysis_id"]), analysis)
        return result

    def apply(self, submission_id: str, note: str = "") -> dict[str, Any]:
        submission = self._submission(submission_id)
        analysis = self.db.latest_analysis(submission_id)
        if not analysis:
            raise ValueError("请先生成分析")
        patch_result = analysis.get("patch_result") or {}
        if not patch_result.get("validated") or not patch_result.get("patched_source"):
            raise ValueError("补丁尚未通过预验证，不能应用")
        sandbox = analysis.get("sandbox_result") or {}
        sample_count = len(self.svc.sandbox.load_samples(submission.platform, submission.problem_id))
        if sample_count > 0 and not sandbox:
            raise ValueError("该题有样例，请先运行沙箱验证再应用补丁")
        if sample_count > 0 and not sandbox.get("verified_full"):
            raise ValueError("样例未全部通过，拒绝应用补丁；请人工检查后再试")
        provider = str(patch_result.get("provider") or "manual")
        try:
            sha = self.store.apply_fix_commit(submission, patch_result["patched_source"], provider, note)
        except GitStoreError as exc:
            raise ValueError(f"写入 fix commit 失败：{exc}") from exc
        patch_result["patch_applied"] = True
        patch_result["fix_commit"] = sha
        patch_result["applied_at"] = datetime.now().astimezone().isoformat()
        analysis["patch_result"] = patch_result
        self.db.update_analysis(int(analysis["analysis_id"]), analysis)
        return {
            "git_commit": sha,
            "provider": provider,
            "note": note,
            "message": "补丁已作为独立 fix commit 写入本地仓库；请自行决定是否提交回 OJ",
        }

    def report_data(self, submission_id: str) -> dict[str, Any]:
        state = self.state(submission_id)
        submission = state["submission"]
        analysis = state["analysis"] or {}
        return {
            "submission": submission,
            "analysis": analysis,
            "verdict_cluster": analysis.get("verdict_cluster") or {},
            "tag_pressure": analysis.get("tag_pressure") or {},
            "suspect_result": analysis.get("suspect_result") or {},
            "patch_result": analysis.get("patch_result") or {},
            "sandbox_result": analysis.get("sandbox_result") or {},
            "samples": state["samples"],
            "sandbox_capability": state["sandbox"],
        }
