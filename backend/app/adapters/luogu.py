"""Luogu receive-only adapter.

This adapter intentionally contains no network client: Luogu forbids crawling submission
records. Data only arrives from the user's browser extension after an explicit click.
"""

from __future__ import annotations

import re
from typing import Any

from ..models import Submission, normalize_verdict, parse_datetime
from .base import OJAdapter, OJAdapterError


class LuoguAdapter(OJAdapter):
    name = "luogu"

    async def fetch_submissions(self, handle: str, limit: int = 100, with_source: bool = True, on_progress=None):
        raise OJAdapterError("洛谷不支持服务端抓取；请通过浏览器扩展或手动导入")

    def from_extension(self, payload: dict[str, Any]) -> Submission:
        if not isinstance(payload, dict):
            raise OJAdapterError("导入数据必须是 JSON 对象")
        problem_id = str(payload.get("problem_id") or "").strip()
        source = str(payload.get("source_code") or "")
        if not problem_id:
            raise OJAdapterError("缺少 problem_id")
        if not source.strip():
            raise OJAdapterError("缺少源码；扩展只收录页面上真实可见的代码")
        native_id = str(payload.get("submission_id") or "").strip()
        sid = native_id or source_hash(source)[:12]
        raw_time = str(payload.get("submitted_at") or "").strip()
        if raw_time and not re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", raw_time):
            # 洛谷展示的是北京时间（UTC+8）：无时区字符串补 +08:00，
            # 避免被 parse_datetime 当作 UTC 而让时间线偏移 8 小时。
            iso_candidate = raw_time.replace(" ", "T")
            if re.match(r"^\d{4}-\d{1,2}-\d{1,2}T\d{1,2}:\d{2}", iso_candidate):
                raw_time = iso_candidate + "+08:00"
        has_time = bool(raw_time)
        return Submission(
            id=f"luogu:{sid}",
            platform="luogu",
            problem_id=problem_id,
            problem_name=str(payload.get("problem_name") or problem_id),
            language=str(payload.get("language") or "C++14"),
            source_code=source,
            verdict=normalize_verdict(payload.get("verdict") or "UNKNOWN"),
            raw_verdict=(str(payload.get("raw_verdict")).strip() or None) if payload.get("raw_verdict") else None,
            submitted_at=parse_datetime(raw_time or None),
            tags=[str(tag) for tag in (payload.get("tags") or [])],
            stats=dict(payload.get("stats") or {}),
            raw={
                "native_id": native_id or None,
                "source": "extension",
                "samples": payload.get("samples") or [],
                # 时间来源：提交页读取到的提交时间才算 oj，缺失时退化为收录时刻。
                "time_source": "oj" if has_time else "fetch",
            },
        )


def source_hash(source: str) -> str:
    from ..models import source_hash as _hash

    return _hash(source)
