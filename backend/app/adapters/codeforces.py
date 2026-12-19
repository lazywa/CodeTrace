"""Codeforces official API adapter with strict serial rate limiting and caching."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from ..models import Submission, normalize_verdict, parse_datetime
from .base import AsyncRateLimiter, FileCache, OJAdapter, OJAdapterError, OJRateLimitError, ProgressCallback

_API = "https://codeforces.com/api"
_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,50}$")
_SKIP_VERDICTS = {"", "TESTING", "PENDING"}
_MAX_CONTESTS_WITH_SOURCE = 8
_MAX_PAGES_PER_CONTEST = 2
_PAGE_SIZE = 1000


class CodeforcesAdapter(OJAdapter):
    name = "codeforces"

    def __init__(self, cfg=None, min_interval: float = 2.1):
        super().__init__(cfg)
        self.limiter = AsyncRateLimiter(min_interval)
        self.cache = FileCache(self.cfg.cache_dir, "cf")

    async def _get(
        self,
        client: httpx.AsyncClient,
        method: str,
        params: dict[str, Any],
        ttl: float,
    ) -> Any:
        key = method + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        cached = self.cache.get(key, ttl)
        if cached is not None:
            return cached
        last_error = "请求失败"
        for attempt in range(2):
            await self.limiter.acquire()
            try:
                response = await client.get(f"{_API}/{method}", params=params)
            except httpx.HTTPError as exc:
                last_error = f"网络错误：{exc}"
                if attempt == 0:
                    await asyncio.sleep(self.limiter.min_interval)
                    continue
                raise OJAdapterError(last_error) from exc
            if response.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                await asyncio.sleep(self.limiter.min_interval)
                continue
            try:
                payload = response.json()
            except ValueError as exc:
                raise OJAdapterError("Codeforces 返回了非 JSON 响应") from exc
            if payload.get("status") != "OK":
                comment = str(payload.get("comment") or "Codeforces API 调用失败")
                if "Call limit exceeded" in comment:
                    if attempt == 0:
                        await asyncio.sleep(self.limiter.min_interval + 0.5)
                        continue
                    raise OJRateLimitError("Codeforces 调用频率超限，请稍后再试") from OJAdapterError(comment)
                raise OJAdapterError(comment)
            result = payload.get("result")
            self.cache.set(key, result)
            return result
        raise OJAdapterError(last_error)

    async def _fetch_status_pages(
        self,
        client: httpx.AsyncClient,
        handle: str,
        limit: int,
        on_progress: ProgressCallback | None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        seen: set[int] = set()
        start = 1
        while len(items) < limit and start <= 5000:
            count = min(_PAGE_SIZE, limit - len(items))
            batch = await self._get(
                client, "user.status", {"handle": handle, "from": start, "count": count}, ttl=300
            )
            if not isinstance(batch, list) or not batch:
                break
            for item in batch:
                sid = item.get("id")
                if isinstance(sid, int) and sid in seen:
                    continue
                if isinstance(sid, int):
                    seen.add(sid)
                items.append(item)
            await self.emit(on_progress, {"type": "progress", "fetched": len(items), "phase": "user.status"})
            if len(batch) < count:
                break
            start += count
        return items[:limit]

    async def _fetch_source_map(
        self,
        client: httpx.AsyncClient,
        handle: str,
        items: list[dict[str, Any]],
        on_progress: ProgressCallback | None,
    ) -> dict[int, str]:
        wanted_by_contest: dict[int, set[int]] = {}
        for item in items:
            problem = item.get("problem") or {}
            contest_id = problem.get("contestId")
            if isinstance(contest_id, int) and isinstance(item.get("id"), int):
                wanted_by_contest.setdefault(contest_id, set()).add(int(item["id"]))
        contests = list(wanted_by_contest)[:_MAX_CONTESTS_WITH_SOURCE]
        source_map: dict[int, str] = {}
        for idx, contest_id in enumerate(contests, 1):
            wanted = wanted_by_contest[contest_id]
            for page in range(1, _MAX_PAGES_PER_CONTEST + 1):
                try:
                    batch = await self._get(
                        client,
                        "contest.status",
                        {"contestId": contest_id, "from": (page - 1) * _PAGE_SIZE + 1, "count": _PAGE_SIZE},
                        ttl=3600,
                    )
                except OJAdapterError as exc:
                    await self.emit(
                        on_progress,
                        {
                            "type": "warning",
                            "phase": "contest.status",
                            "contest_id": contest_id,
                            "message": f"该场源码抓取失败，已跳过：{exc}",
                        },
                    )
                    break
                if not isinstance(batch, list) or not batch:
                    break
                for row in batch:
                    sid = row.get("id")
                    if sid not in wanted:
                        continue
                    author = ((row.get("author") or {}).get("members") or [{}])[0].get("handle", "")
                    if author.lower() != handle.lower():
                        continue
                    code = row.get("code")
                    if isinstance(code, str) and code.strip():
                        source_map[int(sid)] = code
                if all(sid in source_map for sid in wanted) or len(batch) < _PAGE_SIZE:
                    break
            await self.emit(
                on_progress,
                {
                    "type": "progress",
                    "phase": "contest.status",
                    "contest_id": contest_id,
                    "contest_index": idx,
                    "contest_total": len(contests),
                    "sources_found": len(source_map),
                },
            )
        return source_map

    async def fetch_submissions(
        self,
        handle: str,
        limit: int = 100,
        with_source: bool = True,
        on_progress: ProgressCallback | None = None,
    ) -> list[Submission]:
        handle = (handle or "").strip()
        if not _HANDLE_RE.match(handle):
            raise OJAdapterError("Codeforces handle 不合法（只允许字母、数字、_、.、-）")
        limit = max(1, min(int(limit), 5000))
        await self.emit(on_progress, {"type": "progress", "phase": "start", "handle": handle, "limit": limit})
        async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
            raw_items = await self._fetch_status_pages(client, handle, limit, on_progress)
            source_map: dict[int, str] = {}
            if with_source:
                source_map = await self._fetch_source_map(client, handle, raw_items, on_progress)
        submissions: list[Submission] = []
        for item in raw_items:
            verdict_raw = str(item.get("verdict") or "")
            if verdict_raw in _SKIP_VERDICTS:
                continue
            problem = item.get("problem") or {}
            contest_id = problem.get("contestId")
            index = str(problem.get("index") or "")
            problem_id = f"{contest_id}{index}" if contest_id is not None else index
            native_id = item.get("id")
            sid = int(native_id) if isinstance(native_id, int) else 0
            code = source_map.get(sid, "") if with_source else ""
            submissions.append(
                Submission(
                    id=f"cf:{sid or native_id}",
                    platform="codeforces",
                    problem_id=problem_id or "unknown",
                    problem_name=str(problem.get("name") or ""),
                    language=str(item.get("language") or ""),
                    source_code=code,
                    verdict=normalize_verdict(verdict_raw),
                    submitted_at=parse_datetime(item.get("finishedAtTime") or item.get("creationTime")),
                    tags=[str(tag) for tag in (problem.get("tags") or [])],
                    raw_verdict=verdict_raw,
                    duration_ms=item.get("timeConsumedMillis"),
                    memory_bytes=item.get("memoryConsumedBytes"),
                    raw={
                        "native_id": sid or native_id,
                        "contest_id": contest_id,
                        "problem_index": index,
                        "passed_test_count": item.get("passedTestCount"),
                        "source_available": bool(code),
                        "source_note": "" if code else ("源码抓取关闭" if not with_source else "官方接口未返回该场源码"),
                        # 时间取官方 creationTime/finishedAtTime，绝不是抓取时刻。
                        "time_source": "oj",
                        "oj_creation_time": item.get("creationTime"),
                    },
                )
            )
        await self.emit(
            on_progress,
            {
                "type": "progress",
                "phase": "built",
                "submissions": len(submissions),
                "sources": len(source_map),
            },
        )
        return submissions
