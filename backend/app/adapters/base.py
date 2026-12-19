"""Adapter contract, rate limiting and persistent response cache."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..config import Settings, settings
from ..models import Submission


class OJAdapterError(RuntimeError):
    pass


class OJRateLimitError(OJAdapterError):
    pass


class AsyncRateLimiter:
    """Strictly serial limiter: at most one request per `min_interval` seconds."""

    def __init__(self, min_interval: float = 2.0):
        self.min_interval = max(0.0, float(min_interval))
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def acquire(self) -> float:
        async with self._lock:
            now = time.monotonic()
            wait = self.min_interval - (now - self._last)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()
            return self._last


class FileCache:
    def __init__(self, directory: Path, prefix: str = "resp"):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.prefix = prefix

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        return self.directory / f"{self.prefix}_{digest}.json"

    def get(self, key: str, ttl: float) -> Any | None:
        path = self._path(key)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - float(payload.get("saved_at", 0)) > ttl:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        return payload.get("value")

    def set(self, key: str, value: Any) -> None:
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"saved_at": time.time(), "value": value}, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        tmp.replace(path)


ProgressCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


class OJAdapter(ABC):
    name = "base"

    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or settings

    @abstractmethod
    async def fetch_submissions(
        self,
        handle: str,
        limit: int = 100,
        with_source: bool = True,
        on_progress: ProgressCallback | None = None,
    ) -> list[Submission]:
        """Fetch submissions. Implementations must respect platform rate limits."""

    async def emit(self, callback: ProgressCallback | None, event: dict[str, Any]) -> None:
        if not callback:
            return
        result = callback(event)
        if asyncio.iscoroutine(result):
            await result
