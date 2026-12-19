"""Patch sources: offline history reuse and BYOK model providers."""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..db import IndexDB
from ..models import Submission
from .patch import PatchError, make_unified_diff, normalize_patch

_DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "ollama": "http://127.0.0.1:11434/v1",
}

_VERDICT_RANK = {"AC": 6, "PARTIAL": 5, "WA": 4, "RE": 3, "TLE": 2, "MLE": 2, "PE": 1, "CE": 1, "OLE": 0, "UNKNOWN": 0}


@dataclass(slots=True)
class PatchProposal:
    patch: str
    provider: str
    model: str = ""
    fallback: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def history_proposal(db: IndexDB, submission: Submission) -> PatchProposal:
    history = [
        item
        for item in db.all_for_problem(submission.platform, submission.problem_id)
        if item.id != submission.id and item.source_code.strip()
    ]
    if not history:
        raise PatchError("同一题没有可复用的历史源码；请改用模型补丁或手动修复")
    scored = sorted(
        history,
        key=lambda item: (
            -_VERDICT_RANK.get(item.verdict, 0),
            -_similarity(submission.source_code, item.source_code),
            item.submitted_at,
        ),
        reverse=False,
    )
    best = scored[0]
    patch = make_unified_diff(submission.source_code, best.source_code, submission.language)
    return PatchProposal(
        patch=patch,
        provider="history",
        meta={
            "candidate_id": best.id,
            "candidate_verdict": best.verdict,
            "candidate_commit": best.git_commit,
            "similarity": round(_similarity(submission.source_code, best.source_code), 4),
            "note": "从同题历史版本中选择最优候选生成的最小 diff",
        },
    )


def build_prompt(
    submission: Submission,
    analysis: dict[str, Any],
    stderr: str,
    search_replace_fallback: bool = True,
) -> list[dict[str, str]]:
    suspects = (analysis.get("suspect_result") or {}).get("suspect_regions") or []
    suspect_lines = "\n".join(
        f"- L{item.get('start_line')}-{item.get('end_line')} [{item.get('kind')}, {item.get('confidence')}]: {item.get('hint')}"
        for item in suspects[:12]
    ) or "- 未命中静态规则"
    cluster = analysis.get("verdict_cluster") or {}
    chain = " → ".join(
        f"{item['verdict']}(第{item['attempt']}次)" for item in cluster.get("chain", [])[-8:]
    ) or submission.verdict
    context = {
        "platform": submission.platform,
        "problem_id": submission.problem_id,
        "problem_name": submission.problem_name,
        "tags": submission.tags,
        "verdict": submission.verdict,
        "language": submission.language,
        "verdict_chain": chain,
    }
    system = (
        "你是资深竞赛程序员。只输出补丁，不解释。补丁必须是 unified diff，"
        "文件头固定为 a/solution.<ext> 与 b/solution.<ext>。"
        "必须做最小修改，保留原有格式，不要重写整个文件，不要输出代码围栏以外的内容。"
    )
    if search_replace_fallback:
        system += (
            " 在 unified diff 之后另起一行输出 ===SEARCH_REPLACE===，再给出等价的 search/replace 块，"
            "格式为 *** BEGIN SEARCH / *** END SEARCH / *** BEGIN REPLACE / *** END REPLACE。"
        )
    user = (
        f"题目上下文：{json.dumps(context, ensure_ascii=False)}\n"
        f"嫌疑区间：\n{suspect_lines}\n"
        f"运行时 stderr（末 20 行，如有）：\n{stderr[-4000:] or '无'}\n"
        f"原始代码：\n{submission.source_code[:24000]}\n"
        "请给出修复补丁："
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _split_model_output(text: str) -> tuple[str, str | None]:
    marker = "===SEARCH_REPLACE==="
    if marker in text:
        diff_part, sr_part = text.split(marker, 1)
        return normalize_patch(diff_part), sr_part.strip()
    return normalize_patch(text), None


async def llm_proposal(
    submission: Submission,
    analysis: dict[str, Any],
    settings: dict[str, str],
    stderr: str = "",
    search_replace_fallback: bool = True,
) -> PatchProposal:
    provider = (settings.get("provider") or "openai").lower().strip()
    model = (settings.get("model") or "").strip()
    api_key = (settings.get("api_key") or "").strip()
    base = (settings.get("base_url") or _DEFAULT_BASE.get(provider, "")).strip().rstrip("/")
    if not model:
        raise PatchError("还没有配置模型，请先在「同步与导入 → 模型设置」里填写 model")
    if provider in {"openai", "anthropic", "gemini"} and not api_key:
        raise PatchError(f"{provider} 需要 API Key（BYOK），密钥不会离开本机")
    if provider not in _DEFAULT_BASE and not base:
        raise PatchError("自定义 OpenAI-compatible provider 需要填写 base_url")
    messages = build_prompt(submission, analysis, stderr, search_replace_fallback)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    payload: dict[str, Any]

    if provider in {"openai", "ollama"} or provider not in {"anthropic", "gemini"}:
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        url = f"{base}/chat/completions"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": int(settings.get("max_tokens") or 2048),
        }
    elif provider == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
        url = f"{base}/v1/messages"
        payload = {
            "model": model,
            "system": messages[0]["content"],
            "messages": [{"role": "user", "content": messages[1]["content"]}],
            "max_tokens": int(settings.get("max_tokens") or 2048),
            "temperature": 0.1,
        }
    else:
        url = f"{base}/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": messages[0]["content"] + "\n\n" + messages[1]["content"]}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": int(settings.get("max_tokens") or 2048)},
        }

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise PatchError(f"模型请求失败：{exc}") from exc
    if response.status_code >= 400:
        raise PatchError(f"模型返回 {response.status_code}：{response.text[:500]}")
    try:
        data = response.json()
    except ValueError as exc:
        raise PatchError("模型返回内容不是 JSON") from exc
    if provider == "anthropic":
        text = "".join(
            block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
        )
    elif provider == "gemini":
        candidates = data.get("candidates") or []
        text = "".join(
            part.get("text", "")
            for candidate in candidates
            for part in ((candidate.get("content") or {}).get("parts") or [])
        )
    else:
        choices = data.get("choices") or []
        text = (choices[0].get("message") or {}).get("content", "") if choices else ""
    if not text.strip():
        raise PatchError("模型没有返回任何内容")
    primary, fallback = _split_model_output(text)
    return PatchProposal(
        patch=primary,
        fallback=fallback,
        provider="model",
        model=model,
        meta={"provider_type": provider, "base_url": base, "output_chars": len(text)},
    )


async def generate_proposal(
    submission: Submission,
    analysis: dict[str, Any],
    db: IndexDB,
    provider: str,
    stderr: str = "",
) -> PatchProposal:
    provider = (provider or "history").lower().strip()
    if provider == "history":
        return history_proposal(db, submission)
    stored = db.get_settings()
    settings = {
        "provider": stored.get("llm_provider") or provider,
        "base_url": stored.get("llm_base_url") or "",
        "model": stored.get("llm_model") or "",
        "api_key": stored.get("llm_api_key") or "",
        "max_tokens": stored.get("llm_max_tokens") or "2048",
    }
    return await llm_proposal(submission, analysis, settings, stderr=stderr)


__all__ = ["PatchProposal", "history_proposal", "llm_proposal", "generate_proposal", "build_prompt"]
