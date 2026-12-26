"""FastAPI application: REST, WebSocket and static frontend."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import envcheck
from .adapters.base import OJAdapterError, OJRateLimitError
from .config import settings
from .gitstore import GitStoreError
from .models import safe_component
from .report import build_html, build_markdown
from .review import ReviewService
from .sandbox.base import SandboxUnavailable
from .service import CodeTraceService

logger = logging.getLogger("codetrace")
service = CodeTraceService(settings)
review = ReviewService(service)

app = FastAPI(title="CodeTrace", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Access-Control-Request-Private-Network"],
    allow_private_network=True,
)


@app.middleware("http")
async def private_network_access(request: Request, call_next):
    """Allow browser pages to reach the local service when PNA preflight is required."""
    response = await call_next(request)
    if request.method == "OPTIONS" or request.headers.get("access-control-request-private-network") == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(KeyError)
async def key_error_handler(_: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc).strip("'")})


@app.exception_handler(OJRateLimitError)
async def oj_rate_limit_handler(_: Request, exc: OJRateLimitError) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(OJAdapterError)
async def oj_adapter_handler(_: Request, exc: OJAdapterError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(httpx.HTTPError)
async def http_error_handler(_: Request, exc: httpx.HTTPError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"上游请求失败：{exc}"})


@app.exception_handler(SandboxUnavailable)
async def sandbox_unavailable_handler(_: Request, exc: SandboxUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(GitStoreError)
async def gitstore_handler(_: Request, exc: GitStoreError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": f"本地 Git 不可用：{exc}"})


@app.exception_handler(Exception)
async def unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error")
    return JSONResponse(status_code=500, content={"detail": "服务内部错误，请查看后端日志"})


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "name": "CodeTrace", "version": "0.2.0"}


@app.get("/api/env")
async def environment() -> dict[str, Any]:
    return envcheck.check()


@app.get("/api/overview")
async def overview() -> dict[str, Any]:
    result = service.overview()
    result["env"] = envcheck.check()
    return result


@app.get("/api/submissions")
async def submissions(
    verdict: str | None = None,
    platform: str | None = None,
    q: str | None = None,
    tag: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    items = service.db.list(verdict=verdict, platform=platform, query=q, tag=tag, limit=limit)
    return {"items": [item.to_dict() for item in items], "total": len(items)}


@app.get("/api/tags")
async def tags() -> dict[str, Any]:
    """All searchable tags with counts and kinds (problem / custom / verdict)."""
    items = service.db.all_tags()
    return {"items": items, "total": len(items)}


@app.get("/api/submissions/{submission_id}")
async def submission_detail(submission_id: str) -> dict[str, Any]:
    data = service.detail(submission_id)
    if not data:
        raise KeyError(submission_id)
    return data


@app.post("/api/submissions/delete")
async def delete_submissions(payload: dict[str, Any]) -> dict[str, Any]:
    """Batch soft-delete: writes one tombstone commit, then drops the rows from the index."""
    raw_ids = payload.get("ids")
    if raw_ids is not None and not isinstance(raw_ids, list):
        raise ValueError("ids 必须是字符串数组")
    ids = [str(item) for item in (raw_ids or [])]
    if not ids and not payload.get("all_matching"):
        raise ValueError("没有选中任何提交")
    return service.delete_submissions(
        ids,
        verdict=payload.get("verdict") or None,
        platform=payload.get("platform") or None,
        query=payload.get("q") or payload.get("query") or None,
        all_matching=bool(payload.get("all_matching")),
        note=str(payload.get("note") or ""),
    )


@app.get("/api/trash")
async def trash() -> dict[str, Any]:
    return service.trash()


@app.post("/api/trash/restore")
async def restore_from_trash(payload: dict[str, Any]) -> dict[str, Any]:
    raw_ids = payload.get("ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise ValueError("请提供要恢复的 ids 数组")
    return service.restore_submissions([str(item) for item in raw_ids], str(payload.get("note") or ""))


@app.post("/api/trash/purge")
async def purge_trash(payload: dict[str, Any]) -> dict[str, Any]:
    """Permanently erase submissions: Git history is rewritten, so a re-sync works again."""
    raw_ids = payload.get("ids")
    if raw_ids is not None and not isinstance(raw_ids, list):
        raise ValueError("ids 必须是字符串数组")
    ids = [str(item) for item in (raw_ids or [])]
    if not ids:
        raise ValueError("没有选中任何提交")
    return service.purge_submissions(ids, str(payload.get("note") or ""))


@app.get("/api/blacklist")
async def get_blacklist() -> dict[str, Any]:
    items = service.blacklist(refresh=True)
    return {"items": items, "total": len(items)}


@app.post("/api/blacklist")
async def add_blacklist(payload: dict[str, Any]) -> dict[str, Any]:
    raw_ids = payload.get("ids")
    if raw_ids is not None and not isinstance(raw_ids, list):
        raise ValueError("ids 必须是字符串数组")
    return service.add_blacklist(
        platform=payload.get("platform") or None,
        problem_id=payload.get("problem_id") or None,
        problem_name=str(payload.get("problem_name") or ""),
        note=str(payload.get("note") or ""),
        ids=[str(item) for item in (raw_ids or [])],
    )


@app.post("/api/blacklist/remove")
async def remove_blacklist(payload: dict[str, Any]) -> dict[str, Any]:
    raw_items = payload.get("items")
    if raw_items is not None and not isinstance(raw_items, list):
        raise ValueError("items 必须是 {platform, problem_id} 数组")
    raw_ids = payload.get("ids")
    if raw_ids is not None and not isinstance(raw_ids, list):
        raise ValueError("ids 必须是字符串数组")
    return service.remove_blacklist(
        items=[item for item in (raw_items or []) if isinstance(item, dict)],
        ids=[str(item) for item in (raw_ids or [])],
        note=str(payload.get("note") or ""),
    )


@app.post("/api/submissions/{submission_id}/tags")
async def update_submission_tags(submission_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Edit custom tags for one submission (persisted to Git history)."""
    return service.update_tags(
        submission_id,
        tags=payload.get("tags"),
        add=payload.get("add"),
        remove=payload.get("remove"),
        note=str(payload.get("note") or ""),
    )


@app.post("/api/submissions/{submission_id}/time")
async def update_submission_time(submission_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Correct the submission timestamp; the timeline always follows submit time."""
    return service.update_submitted_at(
        submission_id,
        payload.get("submitted_at"),
        str(payload.get("note") or ""),
    )


@app.post("/api/sync")
async def sync(payload: dict[str, Any]) -> dict[str, Any]:
    handle = str(payload.get("handle") or "").strip()
    if not handle:
        raise ValueError("请填写 Codeforces handle")
    return await service.sync_codeforces(
        handle,
        limit=int(payload.get("limit") or 100),
        with_source=bool(payload.get("with_source", True)),
    )


@app.websocket("/ws/sync")
async def websocket_sync(websocket: WebSocket) -> None:
    await websocket.accept()
    handle = (websocket.query_params.get("handle") or "").strip()
    limit = int(websocket.query_params.get("limit") or 100)
    with_source = (websocket.query_params.get("with_source") or "true").lower() != "false"

    async def push(event: dict[str, Any]) -> None:
        await websocket.send_json(event)

    try:
        if not handle:
            await push({"type": "error", "message": "请填写 Codeforces handle"})
            return
        await service.sync_codeforces(handle, limit, with_source, push)
    except Exception as exc:  # keep the socket alive long enough to report the error
        try:
            await push({"type": "error", "message": str(exc)})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except (WebSocketDisconnect, RuntimeError):
            pass


@app.post("/api/import")
async def import_submission(payload: dict[str, Any]) -> dict[str, Any]:
    body = payload.get("submission") if isinstance(payload.get("submission"), dict) else payload
    platform = payload.get("platform") if isinstance(payload.get("submission"), dict) else None
    return service.import_payload(body, platform=platform)


def _extract_body(payload: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    if not isinstance(payload, dict):
        raise ValueError("提取内容必须是 JSON 对象")
    body = payload.get("submission") if isinstance(payload.get("submission"), dict) else payload
    platform = payload.get("platform") if isinstance(payload.get("submission"), dict) else body.get("platform")
    if not platform:
        problem_id = str(body.get("problem_id") or "").upper()
        if problem_id.startswith("P") or str(body.get("source") or "").lower() == "extension":
            platform = "luogu"
    return body, platform


@app.post("/api/extract")
async def extract(payload: dict[str, Any]) -> dict[str, Any]:
    """One-step ingest for Luogu/manual payloads: validate → archive → analyze."""
    body, platform = _extract_body(payload)
    imported = service.import_payload(body, platform=platform)
    if imported["status"] == "error":
        raise ValueError(imported["reason"])
    sid = imported["id"]
    if imported["status"] == "skipped":
        existing = service.db.get(sid)
        blocked = bool(
            "黑名单" in str(imported.get("reason") or "")
            or (
                body.get("problem_id")
                and service.is_blacklisted(
                    str(platform or body.get("platform") or ""),
                    str(body.get("problem_id") or ""),
                )
            )
        )
        if blocked or existing is None:
            return {
                "import": imported,
                "submission_id": sid,
                "analysis": None,
                "blocked": blocked,
                "note": imported.get("reason") or "该提交未被归档",
                "review_url": "#/blacklist" if blocked else "#/trash",
            }
    try:
        analysis = review.analyze(sid)
    except ValueError as exc:
        return {
            "import": imported,
            "submission_id": sid,
            "analysis": None,
            "note": f"已归档，但自动分析未完成：{exc}",
            "review_url": f"#/s/{sid}/analysis",
        }
    return {
        "import": imported,
        "submission_id": sid,
        "analysis": analysis,
        "note": "已归档并生成复盘分析；补丁与沙箱仍按需手动执行",
        "review_url": f"#/s/{sid}/analysis",
    }


@app.post("/api/demo/seed")
async def seed_demo() -> dict[str, Any]:
    return service.seed_demo()


@app.post("/api/reindex")
async def reindex() -> dict[str, Any]:
    return service.reindex()


@app.get("/api/review/{submission_id}")
async def review_state(submission_id: str) -> dict[str, Any]:
    return review.state(submission_id)


@app.post("/api/review/{submission_id}/analyze")
async def review_analyze(submission_id: str) -> dict[str, Any]:
    return review.analyze(submission_id)


@app.post("/api/review/{submission_id}/patch")
async def review_patch(submission_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    provider = str((payload or {}).get("provider") or "history")
    return await review.patch(submission_id, provider)


@app.post("/api/review/{submission_id}/sandbox")
async def review_sandbox(submission_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    preferred = str((payload or {}).get("runner") or "auto")
    return review.sandbox(submission_id, preferred)


@app.post("/api/review/{submission_id}/apply")
async def review_apply(submission_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return review.apply(submission_id, str((payload or {}).get("note") or ""))


@app.get("/api/review/{submission_id}/report.md")
async def report_markdown(submission_id: str) -> Response:
    data = review.report_data(submission_id)
    filename = f"codetrace-report-{safe_component(data['submission']['platform'])}-{safe_component(data['submission']['problem_id'])}.md"
    encoded = quote(filename)
    return Response(
        build_markdown(data),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


@app.get("/api/review/{submission_id}/report")
async def report_html(submission_id: str) -> HTMLResponse:
    return HTMLResponse(build_html(review.report_data(submission_id)))


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    return review.settings_view()


@app.post("/api/settings")
async def post_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return review.save_settings(payload)


@app.get("/api/testdata/{platform}/{problem_id}")
async def get_testdata(platform: str, problem_id: str) -> dict[str, Any]:
    samples = service.sandbox.load_samples(platform, problem_id)
    return {
        "platform": platform,
        "problem_id": problem_id,
        "samples": samples,
        "count": len(samples),
        "path": str(service.sandbox.testdata_path(platform, problem_id)),
    }


@app.post("/api/testdata/{platform}/{problem_id}")
async def post_testdata(platform: str, problem_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return service.sandbox.save_samples(platform, problem_id, payload)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


static_dir: Path = settings.static_dir
app.mount("/", StaticFiles(directory=str(static_dir), html=True, check_dir=False), name="static")


__all__ = ["app"]
