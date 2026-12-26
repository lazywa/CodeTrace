"""SQLite index. It accelerates queries but is never the source of truth."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from .config import Settings, settings
from .gitstore import CommitRecord, GitStore
from .models import VERDICTS, Submission, merge_tags, parse_datetime, verdict_tags

_SUBMISSION_COLUMNS = (
    "id",
    "platform",
    "problem_id",
    "problem_name",
    "language",
    "source_code",
    "verdict",
    "submitted_at",
    "tags",
    "custom_tags",
    "git_commit",
    "raw_verdict",
    "duration_ms",
    "memory_bytes",
    "raw",
    "import_hash",
    "stats",
)


class IndexDB:
    # 黑名单题目永远不进入时间线/统计；子查询按 (platform, problem_id) 关联。
    BLACKLIST_FILTER = (
        "NOT EXISTS (SELECT 1 FROM blacklist b WHERE b.platform = submissions.platform "
        "AND b.problem_id = submissions.problem_id)"
    )

    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or settings
        self.cfg.ensure_dirs()
        self.path = self.cfg.db_path
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS submissions (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    problem_id TEXT NOT NULL,
                    problem_name TEXT NOT NULL,
                    language TEXT NOT NULL,
                    source_code TEXT NOT NULL DEFAULT '',
                    verdict TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '[]',
                    custom_tags TEXT NOT NULL DEFAULT '[]',
                    git_commit TEXT NOT NULL DEFAULT '',
                    raw_verdict TEXT,
                    duration_ms INTEGER,
                    memory_bytes INTEGER,
                    raw TEXT NOT NULL DEFAULT '{}',
                    import_hash TEXT NOT NULL DEFAULT '',
                    stats TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_sub_problem ON submissions(platform, problem_id, submitted_at);
                CREATE INDEX IF NOT EXISTS idx_sub_verdict ON submissions(verdict);
                CREATE INDEX IF NOT EXISTS idx_sub_hash ON submissions(import_hash);

                CREATE TABLE IF NOT EXISTS analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    submission_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_ana_sub ON analyses(submission_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blacklist (
                    platform TEXT NOT NULL,
                    problem_id TEXT NOT NULL,
                    problem_name TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (platform, problem_id)
                );
                """
            )
            # 旧索引迁移：补齐 custom_tags 列（Git 始终是真相源，缺失时为空）。
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(submissions)").fetchall()}
            if "custom_tags" not in cols:
                conn.execute("ALTER TABLE submissions ADD COLUMN custom_tags TEXT NOT NULL DEFAULT '[]'")
            if "stats" not in cols:
                conn.execute("ALTER TABLE submissions ADD COLUMN stats TEXT NOT NULL DEFAULT '{}'")

    @staticmethod
    def _row_to_submission(row: sqlite3.Row) -> Submission:
        return Submission(
            id=row["id"],
            platform=row["platform"],
            problem_id=row["problem_id"],
            problem_name=row["problem_name"],
            language=row["language"],
            source_code=row["source_code"],
            verdict=row["verdict"],
            submitted_at=parse_datetime(row["submitted_at"]),
            tags=json.loads(row["tags"] or "[]"),
            custom_tags=json.loads((row["custom_tags"] if "custom_tags" in row.keys() else "[]") or "[]"),
            git_commit=row["git_commit"] or None,
            raw_verdict=row["raw_verdict"],
            duration_ms=row["duration_ms"],
            memory_bytes=row["memory_bytes"],
            raw=json.loads(row["raw"] or "{}"),
            stats=json.loads((row["stats"] if "stats" in row.keys() else "{}") or "{}"),
        )

    def upsert(self, submission: Submission) -> None:
        values = (
            submission.id,
            submission.platform,
            submission.problem_id,
            submission.problem_name,
            submission.language,
            submission.source_code,
            submission.verdict,
            submission.submitted_at.isoformat(),
            json.dumps(submission.tags, ensure_ascii=False),
            json.dumps(submission.custom_tags, ensure_ascii=False),
            submission.git_commit or "",
            submission.raw_verdict,
            submission.duration_ms,
            submission.memory_bytes,
            json.dumps(submission.raw, ensure_ascii=False, default=str),
            submission.import_hash,
            json.dumps(submission.stats, ensure_ascii=False, default=str),
        )
        columns = ", ".join(_SUBMISSION_COLUMNS)
        placeholders = ", ".join("?" for _ in _SUBMISSION_COLUMNS)
        updates = ", ".join(f"{col}=excluded.{col}" for col in _SUBMISSION_COLUMNS if col != "id")
        with self._conn() as conn:
            conn.execute(
                f"INSERT INTO submissions ({columns}) VALUES ({placeholders}) "
                f"ON CONFLICT(id) DO UPDATE SET {updates}",
                values,
            )

    def get(self, submission_id: str) -> Submission | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM submissions WHERE id=?", (submission_id,)).fetchone()
        return self._row_to_submission(row) if row else None

    def find_by_hash(self, digest: str) -> Submission | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM submissions WHERE import_hash=? ORDER BY submitted_at DESC LIMIT 1",
                (digest,),
            ).fetchone()
        return self._row_to_submission(row) if row else None

    def find_by_native_id(self, platform: str, native_id: str) -> Submission | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM submissions WHERE platform=? AND json_extract(raw, '$.native_id')=? LIMIT 1",
                (platform, native_id),
            ).fetchone()
        return self._row_to_submission(row) if row else None

    @staticmethod
    def _tag_clause(tag: str) -> tuple[str, list[Any]]:
        """Match a tag against problem tags, custom tags and derived verdict tags."""
        needle = tag.strip()
        like = f'%"{needle}"%'
        # json_each requires JSON1 (bundled in modern SQLite); LIKE on the JSON text
        # keeps compatibility with minimal SQLite builds used on some devices.
        parts = ["tags LIKE ?", "custom_tags LIKE ?"]
        params: list[Any] = [like, like]
        verdict_hits = [v for v in sorted(VERDICTS) if needle in verdict_tags(v)]
        if verdict_hits:
            placeholders = ", ".join("?" for _ in verdict_hits)
            parts.append(f"verdict IN ({placeholders})")
            params.extend(verdict_hits)
        return "(" + " OR ".join(parts) + ")", params

    def list(
        self,
        *,
        verdict: str | None = None,
        platform: str | None = None,
        query: str | None = None,
        tag: str | None = None,
        limit: int = 200,
    ) -> list[Submission]:
        clauses: list[str] = [self.BLACKLIST_FILTER]
        params: list[Any] = []
        if verdict:
            clauses.append("verdict=?")
            params.append(verdict.upper())
        if platform:
            clauses.append("platform=?")
            params.append(platform)
        if query:
            clauses.append("(problem_id LIKE ? OR problem_name LIKE ? OR id LIKE ?)")
            like = f"%{query.strip()}%"
            params.extend([like, like, like])
        if tag and tag.strip():
            clause, tparams = self._tag_clause(tag)
            clauses.append(clause)
            params.extend(tparams)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        params.append(max(1, min(int(limit), 2000)))
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM submissions{where} ORDER BY submitted_at DESC LIMIT ?", params
            ).fetchall()
        return [self._row_to_submission(row) for row in rows]

    def all_for_problem(self, platform: str, problem_id: str) -> list[Submission]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM submissions WHERE platform=? AND problem_id=? AND "
                + self.BLACKLIST_FILTER
                + " ORDER BY submitted_at ASC, id ASC",
                (platform, problem_id),
            ).fetchall()
        return [self._row_to_submission(row) for row in rows]

    def count(self) -> int:
        with self._conn() as conn:
            return int(
                conn.execute(f"SELECT COUNT(*) FROM submissions WHERE {self.BLACKLIST_FILTER}").fetchone()[0]
            )

    def list_ids(
        self,
        *,
        verdict: str | None = None,
        platform: str | None = None,
        query: str | None = None,
        tag: str | None = None,
    ) -> list[str]:
        """All ids matching the current filter, ignoring pagination (batch operations)."""
        clauses: list[str] = [self.BLACKLIST_FILTER]
        params: list[Any] = []
        if verdict:
            clauses.append("verdict=?")
            params.append(verdict.upper())
        if platform:
            clauses.append("platform=?")
            params.append(platform)
        if query:
            clauses.append("(problem_id LIKE ? OR problem_name LIKE ? OR id LIKE ?)")
            like = f"%{query.strip()}%"
            params.extend([like, like, like])
        if tag and tag.strip():
            clause, tparams = self._tag_clause(tag)
            clauses.append(clause)
            params.extend(tparams)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT id FROM submissions{where} ORDER BY submitted_at DESC", params
            ).fetchall()
        return [row["id"] for row in rows]

    def all_tags(self) -> list[dict[str, Any]]:
        """Aggregate all searchable tags (problem / custom / verdict) with counts."""
        counts: dict[str, dict[str, Any]] = {}

        def bump(name: str, kind: str) -> None:
            item = counts.setdefault(name, {"tag": name, "count": 0, "kinds": []})
            item["count"] += 1
            if kind not in item["kinds"]:
                item["kinds"].append(kind)

        with self._conn() as conn:
            rows = conn.execute(
                "SELECT tags, custom_tags, verdict FROM submissions WHERE " + self.BLACKLIST_FILTER
            ).fetchall()
        for row in rows:
            for t in json.loads(row["tags"] or "[]"):
                bump(str(t), "problem")
            for t in json.loads((row["custom_tags"] if "custom_tags" in row.keys() else "[]") or "[]"):
                bump(str(t), "custom")
            for t in verdict_tags(row["verdict"]):
                bump(t, "verdict")
        return sorted(counts.values(), key=lambda x: (-x["count"], x["tag"]))

    def remove_many(self, ids: list[str]) -> int:
        """Delete index rows only; Git history keeps the data recoverable."""
        unique = [sid for sid in dict.fromkeys(ids) if sid]
        if not unique:
            return 0
        removed = 0
        with self._conn() as conn:
            for start in range(0, len(unique), 400):
                chunk = unique[start : start + 400]
                placeholders = ", ".join("?" for _ in chunk)
                cur = conn.execute(f"DELETE FROM submissions WHERE id IN ({placeholders})", chunk)
                removed += int(cur.rowcount or 0)
        return removed

    def purge_local(self, ids: list[str]) -> int:
        """Hard-remove index rows and their analyses (Git history is already rewritten)."""
        unique = [sid for sid in dict.fromkeys(ids) if sid]
        if not unique:
            return 0
        removed = 0
        with self._conn() as conn:
            for start in range(0, len(unique), 400):
                chunk = unique[start : start + 400]
                placeholders = ", ".join("?" for _ in chunk)
                cur = conn.execute(f"DELETE FROM submissions WHERE id IN ({placeholders})", chunk)
                removed += int(cur.rowcount or 0)
                conn.execute(f"DELETE FROM analyses WHERE submission_id IN ({placeholders})", chunk)
        return removed

    def sync_blacklist(self, items: list[dict[str, Any]]) -> int:
        """Mirror the Git-backed blacklist into a table so SQL filters stay simple."""
        with self._conn() as conn:
            conn.execute("DELETE FROM blacklist")
            for item in items:
                conn.execute(
                    "INSERT OR REPLACE INTO blacklist(platform, problem_id, problem_name, note, added_at) "
                    "VALUES(?,?,?,?,?)",
                    (
                        str(item.get("platform") or ""),
                        str(item.get("problem_id") or ""),
                        str(item.get("problem_name") or ""),
                        str(item.get("note") or ""),
                        str(item.get("added_at") or ""),
                    ),
                )
        return len(items)

    def list_blacklist(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT platform, problem_id, problem_name, note, added_at FROM blacklist "
                "ORDER BY added_at DESC, platform, problem_id"
            ).fetchall()
        return [dict(row) for row in rows]

    def is_blacklisted(self, platform: str, problem_id: str) -> bool:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM blacklist WHERE platform=? AND problem_id=?", (platform, problem_id)
            ).fetchone()
        return bool(row)

    def stats(self) -> dict[str, Any]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT verdict, platform, problem_id, problem_name, submitted_at, tags, custom_tags, stats "
                "FROM submissions "
                f"WHERE {self.BLACKLIST_FILTER}"
            ).fetchall()
        total = len(rows)
        accepted = sum(1 for row in rows if row["verdict"] == "AC")
        verdicts = Counter(row["verdict"] for row in rows)
        solved = {(row["platform"], row["problem_id"]) for row in rows if row["verdict"] == "AC"}
        attempted = {(row["platform"], row["problem_id"]) for row in rows}
        monthly: Counter[str] = Counter()
        tag_stats: dict[str, Counter[str]] = defaultdict(Counter)
        unsolved: dict[tuple[str, str], dict[str, Any]] = {}
        # 收藏前记录的界面统计聚合：每条提交（主键 id 唯一）只计入一次，避免重复统计或漏统。
        testpoint_stats: Counter[str] = Counter()
        testpoint_total = 0
        stats_covered = 0
        for row in rows:
            when = parse_datetime(row["submitted_at"])
            monthly[when.strftime("%Y-%m")] += 1
            snap = json.loads((row["stats"] if "stats" in row.keys() else "{}") or "{}")
            tp = snap.get("testpoints") or {}
            counts = tp.get("counts") or {}
            if counts:
                stats_covered += 1
                for state, n in counts.items():
                    try:
                        amount = int(n)
                    except (TypeError, ValueError):
                        continue
                    if amount > 0:
                        testpoint_stats[str(state).upper()] += amount
                        testpoint_total += amount
            key = (row["platform"], row["problem_id"])
            if key not in unsolved or when > parse_datetime(unsolved[key]["last_at"]):
                unsolved[key] = {
                    "platform": row["platform"],
                    "problem_id": row["problem_id"],
                    "problem_name": row["problem_name"] if "problem_name" in row.keys() else "",
                    "verdict": row["verdict"],
                    "last_at": row["submitted_at"],
                }
            row_tags = merge_tags(
                json.loads(row["tags"] or "[]"),
                json.loads((row["custom_tags"] if "custom_tags" in row.keys() else "[]") or "[]"),
                row["verdict"],
            )
            for tag in row_tags:
                tag_stats[str(tag)][row["verdict"]] += 1
                tag_stats[str(tag)]["total"] += 1
        # Remove solved problems after the loop using a second lightweight query.
        with self._conn() as conn:
            solved_rows = conn.execute(
                "SELECT DISTINCT platform, problem_id, problem_name FROM submissions "
                f"WHERE verdict='AC' AND {self.BLACKLIST_FILTER}"
            ).fetchall()
        solved_names = {(r["platform"], r["problem_id"]): r["problem_name"] for r in solved_rows}
        unsolved_list = [
            {**item, "problem_name": solved_names.get((item["platform"], item["problem_id"]), item["problem_name"])}
            for key, item in unsolved.items()
            if key not in solved
        ]
        unsolved_list.sort(key=lambda x: x["last_at"], reverse=True)
        tag_rows = []
        for tag, counts in tag_stats.items():
            total_tag = counts["total"]
            failed = total_tag - counts["AC"]
            tag_rows.append(
                {
                    "tag": tag,
                    "total": total_tag,
                    "accepted": counts["AC"],
                    "failed": failed,
                    "fail_rate": round(failed / total_tag, 4) if total_tag else 0.0,
                }
            )
        tag_rows.sort(key=lambda x: (-x["fail_rate"], -x["total"]))
        return {
            "total_submissions": total,
            "accepted_submissions": accepted,
            "acceptance_rate": round(accepted / total, 4) if total else 0.0,
            "solved_problems": len(solved),
            "attempted_problems": len(attempted),
            "verdict_distribution": dict(sorted(verdicts.items())),
            "monthly": [{"month": k, "count": v} for k, v in sorted(monthly.items())],
            "tag_stats": tag_rows[:30],
            "unsolved": unsolved_list[:30],
            "platforms": dict(Counter(row["platform"] for row in rows)),
            # 界面统计快照聚合（收藏前统计 → 收藏后落盘，按提交 ID 去重）。
            "testpoint_stats": dict(sorted(testpoint_stats.items())),
            "testpoint_total": testpoint_total,
            "stats_covered_submissions": stats_covered,
        }

    def add_analysis(self, submission_id: str, kind: str, payload: dict[str, Any]) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO analyses(submission_id, created_at, kind, payload) VALUES(?,?,?,?)",
                (
                    submission_id,
                    datetime.now().astimezone().isoformat(),
                    kind,
                    json.dumps(payload, ensure_ascii=False, default=str),
                ),
            )
            return int(cur.lastrowid)

    def update_analysis(self, analysis_id: int, payload: dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE analyses SET payload=? WHERE id=?", (
                json.dumps(payload, ensure_ascii=False, default=str), int(analysis_id)
            ))

    def latest_analysis(self, submission_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, payload FROM analyses WHERE submission_id=? ORDER BY id DESC LIMIT 1",
                (submission_id,),
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row["payload"] or "{}")
        payload["analysis_id"] = row["id"]
        return payload

    def analyses(self, submission_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, created_at, kind, payload FROM analyses WHERE submission_id=? ORDER BY id DESC",
                (submission_id,),
            ).fetchall()
        result = []
        for row in rows:
            item = json.loads(row["payload"] or "{}")
            item.update({"analysis_id": row["id"], "created_at": row["created_at"], "kind": row["kind"]})
            result.append(item)
        return result

    def set_setting(self, key: str, value: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_setting(self, key: str, default: str = "") -> str:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def get_settings(self) -> dict[str, str]:
        with self._conn() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {row["key"]: row["value"] for row in rows}

    @staticmethod
    def submission_from_record(store: GitStore, record: CommitRecord) -> Submission | None:
        """Rebuild one submission from a commit, or None when the commit is not a submission."""
        meta = record.meta
        if meta.get("kind") != "submission" or not meta.get("id"):
            return None
        source = store.read_submission_source(record)
        source_path = str(meta.get("source_path") or "")
        return Submission(
            id=str(meta["id"]),
            platform=str(meta.get("platform") or "unknown"),
            problem_id=str(meta.get("problem_id") or "unknown"),
            problem_name=str(meta.get("problem_name") or ""),
            language=str(meta.get("language") or ""),
            source_code=source,
            verdict=str(meta.get("verdict") or "UNKNOWN"),
            submitted_at=parse_datetime(meta.get("submitted_at") or record.committed_at),
            tags=list(meta.get("tags") or []),
            custom_tags=list(meta.get("custom_tags") or []),
            git_commit=record.sha,
            raw_verdict=meta.get("raw_verdict"),
            duration_ms=meta.get("duration_ms"),
            memory_bytes=meta.get("memory_bytes"),
            raw={
                "rebuilt_from": record.sha,
                # Keep the blob path so the diff tab still works after a rebuild/restore.
                "source_path": source_path or None,
                "source_available": bool(source),
            },
            stats=dict(meta.get("stats") or {}),
        )

    def rebuild_from_git(self, store: GitStore | None = None) -> dict[str, Any]:
        store = store or GitStore(self.cfg)
        # 黑名单以 Git 文件为真相源，重建索引时一并刷新到本地表。
        try:
            self.sync_blacklist(store.read_blacklist())
        except Exception:  # git 暂时不可用时保持现有表
            pass
        records = store.list_commits()
        hidden = set(store.tombstone_state())
        rebuilt: list[Submission] = []
        hidden_count = 0
        for record in records:
            submission = self.submission_from_record(store, record)
            if not submission:
                continue
            if submission.id in hidden:
                hidden_count += 1
                continue
            rebuilt.append(submission)
        with self._conn() as conn:
            conn.execute("DELETE FROM submissions")
        for submission in rebuilt:
            self.upsert(submission)
        return {
            "commits_scanned": len(records),
            "submissions_rebuilt": len(rebuilt),
            "hidden_deleted": hidden_count,
            "tombstones": len(hidden),
        }

    def restore_from_git(self, store: GitStore, ids: list[str]) -> dict[str, Any]:
        """Re-hydrate specific submissions from their newest Git commit (no full rebuild)."""
        unique = [sid for sid in dict.fromkeys(ids) if sid]
        if not unique:
            return {"restored": 0, "missing": [], "ids": []}
        commits = store.find_submission_commits(unique)
        restored: list[str] = []
        missing: list[str] = []
        for sid in unique:
            sha = commits.get(sid)
            record = store.read_commit(sha) if sha else None
            submission = self.submission_from_record(store, record) if record else None
            if not submission:
                missing.append(sid)
                continue
            self.upsert(submission)
            restored.append(sid)
        return {"restored": len(restored), "missing": missing, "ids": restored}


__all__ = ["IndexDB"]
