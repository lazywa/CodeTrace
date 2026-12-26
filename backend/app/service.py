"""Use-case orchestration: ingest → archive → index → read models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from .adapters.codeforces import CodeforcesAdapter
from .adapters.luogu import LuoguAdapter
from .config import Settings, settings
from .db import IndexDB
from .demo import demo_submissions, demo_testdata
from .gitstore import GitStore, GitStoreError
from .models import (
    Submission,
    canonical_submission_id,
    merge_tags,
    normalize_platform,
    parse_datetime,
    source_hash,
    verdict_tags,
)
from .sandbox.service import SandboxService

ProgressCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


def parse_user_time(value: Any) -> datetime:
    """Strict parse for user-supplied timestamps; naive input is treated as local time."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("请提供提交时间，例如 2024-05-01T12:30:00+08:00")
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    for candidate in (normalized, normalized.replace(" ", "T")):
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            continue
        aware = parsed if parsed.tzinfo else parsed.astimezone()
        return aware.astimezone(timezone.utc)
    raise ValueError("无法解析提交时间，请使用 ISO 8601，例如 2024-05-01T12:30:00+08:00")


class CodeTraceService:
    MAX_BATCH_DELETE = 500

    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or settings
        self.cfg.ensure_dirs()
        self.store = GitStore(self.cfg)
        self.db = IndexDB(self.cfg)
        self.sandbox = SandboxService(self.cfg)
        self.codeforces = CodeforcesAdapter(self.cfg)
        self.luogu = LuoguAdapter(self.cfg)
        self._tomb_cache: dict[str, dict[str, Any]] | None = None
        self._blacklist: list[dict[str, Any]] | None = None
        try:
            self._sync_blacklist()
        except (GitStoreError, OSError):
            # Git 不可用时启动不应失败；黑名单会在下次重建索引时再同步。
            pass

    # ---------- 黑名单 ----------

    def blacklist(self, refresh: bool = False) -> list[dict[str, Any]]:
        """Problem-level block list, stored in the archive repo so it travels with data."""
        if refresh or self._blacklist is None:
            try:
                self._blacklist = self.store.read_blacklist()
            except GitStoreError:
                self._blacklist = self._blacklist or []
        return self._blacklist

    def blacklist_pairs(self, refresh: bool = False) -> set[tuple[str, str]]:
        return {
            (str(item.get("platform") or ""), str(item.get("problem_id") or ""))
            for item in self.blacklist(refresh=refresh)
            if item.get("platform") and item.get("problem_id")
        }

    def is_blacklisted(self, platform: str, problem_id: str) -> bool:
        return (platform, str(problem_id)) in self.blacklist_pairs()

    def _sync_blacklist(self) -> int:
        return self.db.sync_blacklist(self.blacklist(refresh=True))

    def _save_blacklist(self, items: list[dict[str, Any]], note: str = "") -> str:
        commit = self.store.write_blacklist(items, note)
        self._blacklist = items
        self.db.sync_blacklist(items)
        return commit

    def add_blacklist(
        self,
        *,
        platform: str | None = None,
        problem_id: str | None = None,
        problem_name: str = "",
        note: str = "",
        ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Block one problem, or the problems behind a list of submission ids."""
        current = self.blacklist(refresh=True)
        entries: dict[tuple[str, str], dict[str, Any]] = {
            (item["platform"], item["problem_id"]): item for item in current
        }
        added: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

        def add_one(target_platform: str, target_problem: str, target_name: str = "") -> None:
            target_platform = str(target_platform or "").strip()
            target_problem = str(target_problem or "").strip()
            if not target_platform or not target_problem:
                return
            key = (target_platform, target_problem)
            if key in entries:
                return
            entry = {
                "platform": target_platform,
                "problem_id": target_problem,
                "problem_name": str(target_name or ""),
                "note": note.strip(),
                "added_at": now,
            }
            entries[key] = entry
            added.append(entry)

        if platform and problem_id:
            name = problem_name
            if not name:
                known = self.db.all_for_problem(str(platform), str(problem_id))
                name = known[-1].problem_name if known else ""
            add_one(platform, problem_id, name)
        for sid in [str(item).strip() for item in (ids or []) if str(item).strip()]:
            submission = self.db.get(sid)
            if submission:
                add_one(submission.platform, submission.problem_id, submission.problem_name)
        if not added:
            if platform and problem_id:
                raise ValueError("该题目已在黑名单中")
            raise ValueError("请提供 platform 与 problem_id，或选择提交")
        commit = self._save_blacklist(list(entries.values()), note)
        return {
            "added": len(added),
            "items": added,
            "blacklist": self.blacklist(),
            "commit": commit,
            "total": len(self.blacklist()),
        }

    def remove_blacklist(
        self,
        *,
        items: list[dict[str, Any]] | None = None,
        ids: list[str] | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        current = {
            (item["platform"], item["problem_id"]): item for item in self.blacklist(refresh=True)
        }
        targets: set[tuple[str, str]] = set()
        for item in items or []:
            if isinstance(item, dict):
                targets.add((str(item.get("platform") or ""), str(item.get("problem_id") or "")))
        for sid in [str(item).strip() for item in (ids or []) if str(item).strip()]:
            submission = self.db.get(sid)
            if submission:
                targets.add((submission.platform, submission.problem_id))
        targets = {pair for pair in targets if pair[0] and pair[1]}
        removed = [pair for pair in sorted(targets) if pair in current]
        if not removed:
            raise ValueError("选中的题目不在黑名单中")
        drop = set(removed)
        remaining = [item for pair, item in current.items() if pair not in drop]
        commit = self._save_blacklist(remaining, note)
        return {
            "removed": len(removed),
            "items": [{"platform": p, "problem_id": q} for p, q in removed],
            "blacklist": self.blacklist(),
            "commit": commit,
            "total": len(remaining),
        }

    # ---------- 回收站 ----------

    def tombstones(self, refresh: bool = False) -> dict[str, dict[str, Any]]:
        """Soft-deleted submissions, derived from append-only tombstone commits."""
        if refresh or self._tomb_cache is None:
            self._tomb_cache = self.store.tombstone_state()
        return self._tomb_cache

    def tombstone_keys(self, refresh: bool = False) -> set[tuple[str, str]]:
        """(platform, native tail) pairs, so imports using another id namespace stay blocked."""
        keys: set[tuple[str, str]] = set()
        for sid, entry in self.tombstones(refresh=refresh).items():
            item = entry.get("item") if isinstance(entry.get("item"), dict) else {}
            platform = str(item.get("platform") or sid.partition(":")[0])
            tail = str(item.get("native_tail") or sid.rsplit(":", 1)[-1])
            if tail:
                keys.add((platform, tail))
        return keys

    def is_deleted(self, submission_id: str, platform: str | None = None) -> bool:
        if submission_id in self.tombstones():
            return True
        tail = submission_id.rsplit(":", 1)[-1]
        owner = platform or submission_id.partition(":")[0]
        return (owner, tail) in self.tombstone_keys()

    def trash(self) -> dict[str, Any]:
        state = self.tombstones(refresh=True)
        items: list[dict[str, Any]] = []
        for sid, entry in state.items():
            item = entry.get("item") if isinstance(entry.get("item"), dict) else {}
            platform, _, rest = str(sid).partition(":")
            items.append(
                {
                    "id": sid,
                    "platform": item.get("platform") or platform or "unknown",
                    "problem_id": item.get("problem_id") or rest or "",
                    "problem_name": item.get("problem_name") or "",
                    "verdict": item.get("verdict") or "UNKNOWN",
                    "language": item.get("language") or "",
                    "submitted_at": item.get("submitted_at") or "",
                    "deleted_at": entry.get("deleted_at") or "",
                    "commit": entry.get("commit") or "",
                    "note": entry.get("note") or "",
                    "source_available": bool(item.get("source_available", True)),
                }
            )
        items.sort(key=lambda row: row["deleted_at"], reverse=True)
        return {"items": items, "total": len(items)}

    def delete_submissions(
        self,
        ids: list[str] | None = None,
        *,
        verdict: str | None = None,
        platform: str | None = None,
        query: str | None = None,
        all_matching: bool = False,
        note: str = "",
    ) -> dict[str, Any]:
        """Soft-delete submissions: one tombstone commit + index rows removed."""
        if all_matching:
            targets = self.db.list_ids(verdict=verdict, platform=platform, query=query)
        else:
            targets = [str(sid).strip() for sid in (ids or []) if str(sid).strip()]
        targets = [sid for sid in dict.fromkeys(targets) if sid]
        if not targets:
            raise ValueError("没有选中任何提交")
        if len(targets) > self.MAX_BATCH_DELETE:
            raise ValueError(
                f"单次最多删除 {self.MAX_BATCH_DELETE} 条，当前 {len(targets)} 条；请先筛选或分批操作"
            )
        deleted_ids = set(self.tombstones())
        rows = [(sid, self.db.get(sid)) for sid in targets]
        found = [
            (sid, submission)
            for sid, submission in rows
            if submission is not None and sid not in deleted_ids
        ]
        missing = [
            sid for sid, submission in rows if submission is None or sid in deleted_ids
        ]
        if not found:
            raise ValueError("选中的提交都不在索引中，可能已被删除")
        items = [
            {
                "id": submission.id,
                "native_tail": submission.id.rsplit(":", 1)[-1],
                "platform": submission.platform,
                "problem_id": submission.problem_id,
                "problem_name": submission.problem_name,
                "verdict": submission.verdict,
                "language": submission.language,
                "submitted_at": submission.submitted_at.isoformat(),
                "git_commit": submission.git_commit or "",
                "source_available": submission.source_available,
            }
            for _, submission in found
        ]
        commit = self.store.write_tombstone("delete", items, note.strip())
        removed = self.db.remove_many([submission.id for _, submission in found])
        self._tomb_cache = None
        return {
            "deleted": removed,
            "ids": [submission.id for _, submission in found],
            "missing": missing,
            "commit": commit,
            "note": note.strip(),
            "recoverable": True,
            "total_after": self.db.count(),
        }

    def restore_submissions(self, ids: list[str], note: str = "") -> dict[str, Any]:
        """Undo a soft delete by appending a restore tombstone, then rehydrating the index."""
        targets = [str(sid).strip() for sid in (ids or []) if str(sid).strip()]
        targets = [sid for sid in dict.fromkeys(targets) if sid]
        if not targets:
            raise ValueError("没有选中任何提交")
        state = self.tombstones(refresh=True)
        in_trash = [sid for sid in targets if sid in state]
        not_in_trash = [sid for sid in targets if sid not in state]
        if not in_trash:
            raise ValueError("选中的提交不在回收站中")
        commits = self.store.find_submission_commits(in_trash)
        restorable = [sid for sid in in_trash if sid in commits]
        lost = [sid for sid in in_trash if sid not in commits]
        if not restorable:
            raise ValueError("这些提交在 Git 历史里找不到对应源码，无法恢复")
        blocked = [
            sid
            for sid in restorable
            if self.is_blacklisted(
                str((state[sid].get("item") or {}).get("platform") or ""),
                str((state[sid].get("item") or {}).get("problem_id") or ""),
            )
        ]
        if len(blocked) == len(restorable):
            raise ValueError("这些题目的提交在黑名单中，恢复后也不会出现在时间线；请先移除黑名单")
        restorable = [sid for sid in restorable if sid not in blocked]
        lost.extend(blocked)
        items = [
            state[sid]["item"] if isinstance(state[sid].get("item"), dict) else {"id": sid}
            for sid in restorable
        ]
        commit = self.store.write_tombstone("restore", items, note.strip())
        self._tomb_cache = None
        result = self.db.restore_from_git(self.store, restorable)
        return {
            "restored": result["restored"],
            "ids": result["ids"],
            "missing": not_in_trash + lost + result["missing"],
            "commit": commit,
            "note": note.strip(),
        }

    def purge_submissions(self, ids: list[str], note: str = "") -> dict[str, Any]:
        """Permanently remove submissions by rewriting Git history.

        Unlike a soft delete, nothing is left behind: commits (and their blobs), fixes and
        tombstone records for these submissions are dropped, so a later sync/import of the
        same submission is archived again as if it had never existed.
        """
        targets = [str(sid).strip() for sid in (ids or []) if str(sid).strip()]
        targets = [sid for sid in dict.fromkeys(targets) if sid]
        if not targets:
            raise ValueError("没有选中任何提交")
        if len(targets) > self.MAX_BATCH_DELETE:
            raise ValueError(
                f"单次最多永久删除 {self.MAX_BATCH_DELETE} 条，当前 {len(targets)} 条；请分批操作"
            )
        state = self.tombstones(refresh=True)
        entries: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        for sid in targets:
            if sid in state:
                item = dict(state[sid].get("item") or {})
                item["id"] = sid
                item.setdefault("deleted_at", state[sid].get("deleted_at") or "")
                entries[sid] = item
                continue
            submission = self.db.get(sid)
            if not submission:
                missing.append(sid)
                continue
            entries[sid] = {
                "id": submission.id,
                "native_tail": submission.id.rsplit(":", 1)[-1],
                "platform": submission.platform,
                "problem_id": submission.problem_id,
                "problem_name": submission.problem_name,
                "verdict": submission.verdict,
                "language": submission.language,
                "submitted_at": submission.submitted_at.isoformat(),
                "git_commit": submission.git_commit or "",
                "source_available": submission.source_available,
            }
        if not entries:
            raise ValueError("选中的提交都已不存在")

        pairs: set[tuple[str, str]] = set()
        for entry in entries.values():
            platform = str(entry.get("platform") or "")
            tail = str(entry.get("native_tail") or str(entry.get("id") or "").rsplit(":", 1)[-1])
            if platform and tail:
                pairs.add((platform, tail))

        # 其余回收站条目在重写历史后会丢失墓碑提交，这里一并保留下来。
        remaining: list[dict[str, Any]] = []
        for sid, entry in state.items():
            if sid in entries:
                continue
            item = dict(entry.get("item") or {})
            item["id"] = sid
            item.setdefault("deleted_at", entry.get("deleted_at") or "")
            remaining.append(item)

        rewrite = self.store.rewrite_history(entries.keys(), pairs, note)
        if remaining:
            self.store.write_tombstone("delete", remaining, "历史重写后保留的回收站记录")
        self._tomb_cache = None
        self.db.purge_local(list(entries))
        try:
            # 索引整体对齐重写后的仓库，顺带清掉同一原生 id 的别名行。
            rebuilt = self.db.rebuild_from_git(self.store)
        except GitStoreError:
            rebuilt = {"submissions_rebuilt": self.db.count()}
        return {
            "purged": len(entries),
            "ids": list(entries),
            "missing": missing,
            "rewrite": rewrite,
            "recovered_to_trash": len(remaining),
            "index": rebuilt,
            "note": note.strip(),
            "total_after": len(self.db.list_ids()),
            "reimport_allowed": True,
        }

    def update_submitted_at(self, submission_id: str, value: Any, note: str = "") -> dict[str, Any]:
        """Correct a submission's timestamp; Codeforces/import dedupe keeps the new value."""
        submission = self.db.get(submission_id)
        if not submission:
            raise KeyError(submission_id)
        when = parse_user_time(value)
        now = datetime.now(timezone.utc)
        if when > now + timedelta(days=1):
            raise ValueError("提交时间不能晚于当前时间")
        if when.year < 2000:
            raise ValueError("提交时间过早，请检查年份（建议 2000 年之后）")
        previous = submission.submitted_at
        if when == previous:
            return {
                "changed": False,
                "id": submission.id,
                "submitted_at": previous.isoformat(),
                "reason": "时间未变化",
            }
        updated = Submission(
            id=submission.id,
            platform=submission.platform,
            problem_id=submission.problem_id,
            problem_name=submission.problem_name,
            language=submission.language,
            source_code=submission.source_code,
            verdict=submission.verdict,
            submitted_at=when,
            tags=list(submission.tags),
            custom_tags=list(submission.custom_tags),
            raw_verdict=submission.raw_verdict,
            duration_ms=submission.duration_ms,
            memory_bytes=submission.memory_bytes,
            raw=dict(submission.raw or {}),
            stats=dict(submission.stats or {}),
        )
        updated.raw["time_source"] = "manual"
        updated.raw["retimed_from"] = previous.isoformat()
        sha = self.store.retime_submission(
            updated, str((submission.raw or {}).get("source_path") or ""), note
        )
        self.db.upsert(updated)
        return {
            "changed": True,
            "id": submission.id,
            "submitted_at": when.isoformat(),
            "previous": previous.isoformat(),
            "git_commit": sha,
            "time_source": "manual",
            "settings_note": "后续从 Codeforces 同步时，已存在的提交不会被抓取时间覆盖",
        }

    def update_tags(
        self,
        submission_id: str,
        *,
        tags: list[str] | None = None,
        add: list[str] | None = None,
        remove: list[str] | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        """Edit custom tags for a submission and persist them to Git (source of truth).

        Pass `tags` to replace all custom tags, or `add`/`remove` to patch them.
        Verdict-derived tags and OJ problem tags are not stored here — they are derived
        automatically so CE/TLE etc. remain searchable without rewriting history.
        """
        submission = self.db.get(submission_id)
        if not submission:
            raise KeyError(submission_id)
        current = list(submission.custom_tags)
        if tags is not None:
            if not isinstance(tags, list):
                raise ValueError("tags 必须是字符串数组")
            current = [str(t).strip() for t in tags if str(t).strip()]
        else:
            for t in add or []:
                name = str(t).strip()
                if name and name not in current:
                    current.append(name)
            drop = {str(t).strip() for t in remove or []}
            current = [t for t in current if t not in drop]
        # Dedupe preserving order, cap length and count to keep metadata tidy.
        seen: set[str] = set()
        cleaned: list[str] = []
        for t in current:
            if t not in seen:
                seen.add(t)
                cleaned.append(t[:40])
        cleaned = cleaned[:20]
        if cleaned == list(submission.custom_tags):
            return {
                "changed": False,
                "id": submission.id,
                "custom_tags": cleaned,
                "all_tags": merge_tags(submission.tags, cleaned, submission.verdict),
                "reason": "标签未变化",
            }
        updated = Submission(
            id=submission.id,
            platform=submission.platform,
            problem_id=submission.problem_id,
            problem_name=submission.problem_name,
            language=submission.language,
            source_code=submission.source_code,
            verdict=submission.verdict,
            submitted_at=submission.submitted_at,
            tags=list(submission.tags),
            custom_tags=cleaned,
            raw_verdict=submission.raw_verdict,
            duration_ms=submission.duration_ms,
            memory_bytes=submission.memory_bytes,
            raw=dict(submission.raw or {}),
            stats=dict(submission.stats or {}),
        )
        sha = self.store.tag_submission(
            updated, str((submission.raw or {}).get("source_path") or ""), note
        )
        self.db.upsert(updated)
        return {
            "changed": True,
            "id": submission.id,
            "custom_tags": cleaned,
            "verdict_tags": verdict_tags(updated.verdict),
            "all_tags": updated.all_tags,
            "git_commit": sha,
        }

    def archive(self, submission: Submission, *, dedupe: str = "id") -> dict[str, Any]:
        """Archive one submission; returns archived/skipped/error without raising for duplicates."""
        if self.is_blacklisted(submission.platform, submission.problem_id):
            return {
                "status": "skipped",
                "id": submission.id,
                "reason": "该题目在黑名单中，永久不进入时间线；如需收录请先在「黑名单」移除",
            }
        try:
            if self.is_deleted(submission.id, submission.platform):
                return {
                    "status": "skipped",
                    "id": submission.id,
                    "reason": "该提交在回收站中；如需重新收录，请先从回收站恢复",
                }
        except GitStoreError:
            pass
        if dedupe == "id":
            existing = self.db.get(submission.id)
            if existing:
                # 扩展纠正：旧记录的时间是抓取时刻（time_source=fetch / unknown），
                # 重新收录带来 OJ 真实提交时间（time_source=oj）时，允许覆盖纠错，
                # 一并更新判题结果与题名；保留用户手动打的自定义标签。
                new_ts = (submission.raw or {}).get("time_source")
                old_ts = (existing.raw or {}).get("time_source")
                if (
                    submission.source_available
                    and new_ts == "oj"
                    and old_ts in ("fetch", "unknown", None)
                ):
                    if existing.custom_tags:
                        submission.custom_tags = list(existing.custom_tags)
                    try:
                        sha = self.store.archive_submission(submission, name_suffix="reparse")
                    except GitStoreError as exc:
                        return {"status": "error", "id": submission.id, "reason": str(exc)}
                    self.db.upsert(submission)
                    return {
                        "status": "updated",
                        "id": submission.id,
                        "git_commit": sha,
                        "reason": "已用 OJ 真实提交时间与判题结果纠正旧记录",
                    }
                # A metadata-only archive can be upgraded later without rewriting history.
                if not existing.source_available and submission.source_available:
                    # 时间线以提交时间为准：补齐源码时保留已有时间，不让抓取时间覆盖。
                    submission.submitted_at = existing.submitted_at
                    if existing.custom_tags:
                        submission.custom_tags = list(existing.custom_tags)
                    submission.raw = dict(submission.raw)
                    submission.raw["time_source"] = (existing.raw or {}).get("time_source") or "preserved"
                    try:
                        sha = self.store.archive_submission(submission, name_suffix="source")
                    except GitStoreError as exc:
                        return {"status": "error", "id": submission.id, "reason": str(exc)}
                    self.db.upsert(submission)
                    return {
                        "status": "upgraded",
                        "id": submission.id,
                        "git_commit": sha,
                        "reason": "已补齐源码（保留原时间线与元数据 commit）",
                    }
                return {"status": "skipped", "id": submission.id, "reason": "该提交已归档"}
        if dedupe == "hash" and self.db.find_by_hash(submission.import_hash):
            existing = self.db.find_by_hash(submission.import_hash)
            return {
                "status": "skipped",
                "id": existing.id if existing else submission.id,
                "reason": "源码摘要已存在，避免重复归档",
            }
        try:
            sha = self.store.archive_submission(submission)
        except GitStoreError as exc:
            return {"status": "error", "id": submission.id, "reason": str(exc)}
        self.db.upsert(submission)
        return {
            "status": "archived",
            "id": submission.id,
            "git_commit": sha,
            "problem_id": submission.problem_id,
            "verdict": submission.verdict,
        }

    def import_payload(self, payload: dict[str, Any], *, platform: str | None = None) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("导入内容必须是 JSON 对象")
        source = str(payload.get("source_code") or "")
        if not source.strip():
            raise ValueError("source_code 不能为空；不归档占位代码")
        p = normalize_platform(platform or payload.get("platform") or "manual")
        if p == "luogu":
            submission = self.luogu.from_extension(payload)
        else:
            given_id = str(payload.get("id") or "").strip()
            native_id = str(payload.get("submission_id") or "").strip()
            if not native_id and given_id:
                # `id: "cf:123"` 是完整 id，原生 id 只取末段。
                native_id = given_id.rsplit(":", 1)[-1] if ":" in given_id else given_id
            digest = source_hash(source)[:12]
            sid = native_id or digest
            canonical_id = canonical_submission_id(p, sid, given_id)
            raw_time = str(payload.get("submitted_at") or "").strip()
            submission = Submission(
                id=canonical_id,
                platform=p,
                problem_id=str(payload.get("problem_id") or "").strip(),
                problem_name=str(payload.get("problem_name") or payload.get("problem_id") or ""),
                language=str(payload.get("language") or "C++17"),
                source_code=source,
                verdict=str(payload.get("verdict") or "UNKNOWN"),
                submitted_at=parse_datetime(raw_time),
                tags=[str(tag) for tag in (payload.get("tags") or [])],
                custom_tags=[str(tag) for tag in (payload.get("custom_tags") or [])],
                stats=dict(payload.get("stats") or {}),
                raw={
                    "native_id": native_id or None,
                    "source": payload.get("source") or "manual",
                    "samples": payload.get("samples") or [],
                    "time_source": "manual" if raw_time else "fetch",
                },
            )
        if not submission.problem_id:
            raise ValueError("缺少 problem_id")
        dedupe = "id" if submission.raw.get("native_id") else "hash"
        result = self.archive(submission, dedupe=dedupe)
        samples = payload.get("samples")
        if result["status"] == "archived" and isinstance(samples, list) and samples:
            try:
                self.sandbox.save_samples(
                    submission.platform,
                    submission.problem_id,
                    {"samples": samples},
                )
                result["samples_saved"] = len(samples)
            except ValueError as exc:
                result["samples_warning"] = str(exc)
        return result

    async def sync_codeforces(
        self,
        handle: str,
        limit: int = 100,
        with_source: bool = True,
        on_progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        submissions = await self.codeforces.fetch_submissions(handle, limit, with_source, on_progress)
        summary = {
            "platform": "codeforces",
            "handle": handle,
            "fetched": len(submissions),
            "archived": 0,
            "skipped": 0,
            "errors": [],
            "with_source": with_source,
        }
        for submission in submissions:
            result = self.archive(submission, dedupe="id")
            if result["status"] == "archived":
                summary["archived"] += 1
            elif result["status"] == "skipped":
                summary["skipped"] += 1
            else:
                summary["errors"].append(result)
            await self._emit(on_progress, {"type": "archived", **result})
        await self._emit(on_progress, {"type": "done", **summary})
        return summary

    @staticmethod
    async def _emit(callback: ProgressCallback | None, event: dict[str, Any]) -> None:
        if not callback:
            return
        result = callback(event)
        if hasattr(result, "__await__"):
            await result

    def seed_demo(self) -> dict[str, Any]:
        result = {"requested": 0, "archived": 0, "skipped": 0, "errors": []}
        for submission in demo_submissions():
            result["requested"] += 1
            outcome = self.archive(submission, dedupe="id")
            if outcome["status"] == "archived":
                result["archived"] += 1
            elif outcome["status"] == "skipped":
                result["skipped"] += 1
            else:
                result["errors"].append(outcome)
        demo_testdata(self.cfg)
        return result

    def reindex(self) -> dict[str, Any]:
        return self.db.rebuild_from_git(self.store)

    def overview(self) -> dict[str, Any]:
        stats = self.db.stats()
        commits = self.store.list_commits()
        try:
            deleted = len(self.tombstones(refresh=True))
        except GitStoreError:
            deleted = 0
        try:
            blocked = len(self.blacklist(refresh=True))
        except GitStoreError:
            blocked = 0
        return {
            "repo_path": str(self.cfg.repo_dir),
            "index_path": str(self.cfg.db_path),
            "commit_count": len(commits),
            "indexed_submissions": self.db.count(),
            "deleted_submissions": deleted,
            "blacklisted_problems": blocked,
            "stats": stats,
            "sandbox": self.sandbox.runner_info(),
        }

    def detail(self, submission_id: str) -> dict[str, Any] | None:
        submission = self.db.get(submission_id)
        if not submission:
            return None
        if self.is_blacklisted(submission.platform, submission.problem_id):
            return None
        data = submission.to_dict()
        data["source_path"] = (submission.raw or {}).get("source_path")
        data["source_note"] = (submission.raw or {}).get("source_note")
        data["time_source"] = (submission.raw or {}).get("time_source") or "unknown"
        history = self.db.all_for_problem(submission.platform, submission.problem_id)
        previous = [item for item in history if item.submitted_at < submission.submitted_at]
        data["previous_id"] = previous[-1].id if previous else None
        data["attempt_index"] = next(
            (idx + 1 for idx, item in enumerate(history) if item.id == submission.id), 0
        )
        data["history"] = [
            {
                "id": item.id,
                "verdict": item.verdict,
                "submitted_at": item.submitted_at.isoformat(),
                "git_commit": item.git_commit,
            }
            for item in history
        ]
        data["diff"] = ""
        if previous and submission.git_commit and (submission.raw or {}).get("source_path"):
            prev = previous[-1]
            prev_path = (prev.raw or {}).get("source_path")
            if prev_path and prev.git_commit:
                data["diff"] = self.store.diff_blobs(
                    prev.git_commit, prev_path, submission.git_commit, submission.raw["source_path"]
                )
        return data
