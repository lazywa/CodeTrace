"""Git-backed archive: every imported submission is an immutable commit."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .config import Settings, find_git, settings
from .models import Submission, commit_body, extension_for_language, parse_commit_body, parse_datetime, safe_component


class GitStoreError(RuntimeError):
    pass


@dataclass(slots=True)
class CommitRecord:
    sha: str
    committed_at: datetime
    subject: str
    body: str
    meta: dict[str, Any]
    paths: list[str]

    @property
    def kind(self) -> str:
        return str(self.meta.get("kind", "submission"))


class GitStore:
    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or settings
        self.cfg.ensure_dirs()
        self.repo = self.cfg.repo_dir
        self._repo_ready = False
        self._git_exe = find_git()

    def _git(
        self,
        args: Iterable[str],
        *,
        check: bool = True,
        input_text: str | None = None,
        env_extra: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.setdefault("LC_ALL", "C.UTF-8")
        if env_extra:
            env.update(env_extra)
        try:
            proc = subprocess.run(
                [self._git_exe, "-C", str(self.repo), *args],
                input=input_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=60,
            )
        except FileNotFoundError as exc:
            raise GitStoreError("未找到 git，请安装 Git 或确认 Git 在 PATH 中（也可重启 CodeTrace 让其重新探测）") from exc
        except subprocess.TimeoutExpired as exc:
            raise GitStoreError("Git 操作超时") from exc
        if check and proc.returncode != 0:
            raise GitStoreError((proc.stderr or proc.stdout or "Git 操作失败").strip())
        return proc

    def _ensure_repo(self) -> None:
        if self._repo_ready:
            return
        if not (self.repo / ".git").exists():
            self._git(["init", "--quiet"])
        # Local identity keeps archive commits deterministic on machines without global git config.
        self._git(["config", "user.name", "CodeTrace"])
        self._git(["config", "user.email", "codetrace@local"])
        self._git(["config", "core.autocrlf", "false"])
        attrs = self.repo / ".gitattributes"
        if not attrs.exists() or attrs.read_text(encoding="utf-8", errors="replace") != "* -text\n":
            attrs.write_text("* -text\n", encoding="utf-8", newline="\n")
        if not self._has_commits():
            self._commit_paths(
                [".gitattributes"],
                "chore: initialize CodeTrace archive\n\n---codetrace-meta---\n{\"kind\": \"bootstrap\"}\n---/codetrace-meta---\n",
                datetime.now(),
            )
        self._repo_ready = True

    def _has_commits(self) -> bool:
        proc = self._git(["rev-parse", "--verify", "HEAD"], check=False)
        return proc.returncode == 0

    def _commit_paths(self, paths: list[str], message: str, when: datetime) -> str:
        self._git(["add", "--", *paths])
        stamp = when.astimezone().isoformat(timespec="seconds")
        env = {
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_DATE": stamp,
        }
        self._git(["commit", "--quiet", "-m", message], env_extra=env)
        return self._git(["rev-parse", "HEAD"]).stdout.strip()

    @staticmethod
    def _safe_suffix(submission_id: str) -> str:
        tail = submission_id.rsplit(":", 1)[-1]
        return safe_component(tail, "submission")[:80]

    def archive_submission(self, submission: Submission, name_suffix: str = "") -> str:
        """Write source (or a metadata sidecar) and create one commit."""
        self._ensure_repo()
        ext = extension_for_language(submission.language)
        stamp = submission.submitted_at.strftime("%Y-%m-%d_%H%M%S")
        relative_dir = Path(submission.platform) / safe_component(submission.problem_id)
        suffix = self._safe_suffix(submission.id)
        if name_suffix:
            suffix += f"_{safe_component(name_suffix, 'extra')}"
        if submission.source_available:
            filename = f"{stamp}_{suffix}.{ext}"
            relative = relative_dir / filename
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(submission.source_code.encode("utf-8"))
        else:
            filename = f"{stamp}_{suffix}.meta.json"
            relative = relative_dir / filename
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(
                json.dumps(submission.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
                newline="\n",
            )
        rel_posix = relative.as_posix()
        submission.raw = dict(submission.raw)
        submission.raw["source_path"] = rel_posix
        submission.raw["source_available"] = submission.source_available
        meta = submission.to_meta(rel_posix)
        subject = f"{submission.platform}/{submission.problem_id}: {submission.verdict} · {submission.problem_name}"
        message = f"{subject}\n\n" + commit_body(meta)
        sha = self._commit_paths([rel_posix], message, submission.submitted_at)
        submission.git_commit = sha
        return sha

    def apply_fix_commit(
        self,
        submission: Submission,
        patched_source: str,
        provider: str,
        note: str = "",
    ) -> str:
        """Append a fix commit; never overwrite the original submission file."""
        self._ensure_repo()
        ext = extension_for_language(submission.language)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d_%H%M%S")
        relative = (
            Path("fixes")
            / safe_component(submission.platform)
            / safe_component(submission.problem_id)
            / f"{stamp}_{self._safe_suffix(submission.id)}_{safe_component(provider)}.{ext}"
        )
        full = self.repo / relative
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(patched_source.encode("utf-8"))
        meta = {
            "kind": "fix",
            "platform": submission.platform,
            "problem_id": submission.problem_id,
            "problem_name": submission.problem_name,
            "original_id": submission.id,
            "original_commit": submission.git_commit,
            "provider": provider,
            "source_path": relative.as_posix(),
            "language": submission.language,
            "created_at": datetime.now().astimezone().isoformat(),
        }
        subject = f"fix: {submission.platform}/{submission.problem_id} · {self._safe_suffix(submission.id)}"
        body = subject + "\n\n" + commit_body(meta, note or f"AI-assisted fix via {provider}")
        return self._commit_paths([relative.as_posix()], body, datetime.now())

    # ---------- 提交时间校正：追加一条 edit commit，时间以提交时间为准 ----------

    def retime_submission(self, submission: Submission, previous_path: str = "", note: str = "") -> str:
        """Re-archive one submission with a corrected `submitted_at`.

        The commit itself is stamped `now` (so the log stays append-only), while the
        embedded metadata keeps the real submission time. The old blob is removed from
        the working tree so the file name always matches the submission timestamp.
        """
        self._ensure_repo()
        ext = extension_for_language(submission.language)
        stamp = submission.submitted_at.astimezone().strftime("%Y-%m-%d_%H%M%S")
        relative_dir = Path(submission.platform) / safe_component(submission.problem_id)
        suffix = self._safe_suffix(submission.id) + "_retime"
        if submission.source_available:
            relative = relative_dir / f"{stamp}_{suffix}.{ext}"
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(submission.source_code.encode("utf-8"))
        else:
            relative = relative_dir / f"{stamp}_{suffix}.meta.json"
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(
                json.dumps(submission.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
                newline="\n",
            )
        rel_posix = relative.as_posix()
        submission.raw = dict(submission.raw)
        submission.raw["source_path"] = rel_posix
        submission.raw["source_available"] = submission.source_available
        meta = submission.to_meta(rel_posix)
        meta["retimed"] = True
        if previous_path:
            meta["previous_path"] = previous_path
        subject = (
            f"edit: {submission.platform}/{submission.problem_id} 提交时间 → "
            f"{submission.submitted_at.isoformat()}"
        )
        message = subject + "\n\n" + commit_body(meta, note or "手动校正提交时间")
        self._git(["add", "--", rel_posix])
        if previous_path and previous_path != rel_posix:
            # `--ignore-unmatch` keeps this safe when the old blob was already gone.
            self._git(["rm", "--quiet", "--ignore-unmatch", "--", previous_path], check=False)
        stamp_env = datetime.now().astimezone().isoformat(timespec="seconds")
        env = {"GIT_AUTHOR_DATE": stamp_env, "GIT_COMMITTER_DATE": stamp_env}
        self._git(["commit", "--quiet", "-m", message], env_extra=env)
        sha = self._git(["rev-parse", "HEAD"]).stdout.strip()
        submission.git_commit = sha
        return sha

    def tag_submission(
        self, submission: Submission, previous_path: str = "", note: str = ""
    ) -> str:
        """Re-archive one submission to persist custom tags (append-only commit).

        Source code and submitted_at stay untouched; only `custom_tags` in the embedded
        metadata changes. The commit itself is stamped `now` so the log stays append-only.
        """
        self._ensure_repo()
        ext = extension_for_language(submission.language)
        stamp = submission.submitted_at.astimezone().strftime("%Y-%m-%d_%H%M%S")
        relative_dir = Path(submission.platform) / safe_component(submission.problem_id)
        # 每次标签编辑用唯一后缀，保证连续编辑也能产生新的 Git blob/commit，
        # 否则有源码的提交（标签只在 commit meta）会因工作区无变化而提交失败。
        edit_token = datetime.now().astimezone().strftime("%Y%m%d%H%M%S%f")
        suffix = self._safe_suffix(submission.id) + f"_tags_{edit_token}"
        if submission.source_available:
            relative = relative_dir / f"{stamp}_{suffix}.{ext}"
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(submission.source_code.encode("utf-8"))
        else:
            relative = relative_dir / f"{stamp}_{suffix}.meta.json"
            full = self.repo / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(
                json.dumps(submission.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
                newline="\n",
            )
        rel_posix = relative.as_posix()
        submission.raw = dict(submission.raw)
        submission.raw["source_path"] = rel_posix
        submission.raw["source_available"] = submission.source_available
        meta = submission.to_meta(rel_posix)
        meta["tagged"] = True
        if previous_path:
            meta["previous_path"] = previous_path
        tags_text = "、".join(submission.custom_tags) if submission.custom_tags else "（清空）"
        subject = f"edit: {submission.platform}/{submission.problem_id} 标签 → {tags_text}"
        message = subject + "\n\n" + commit_body(meta, note or "手动编辑标签")
        self._git(["add", "--", rel_posix])
        if previous_path and previous_path != rel_posix:
            self._git(["rm", "--quiet", "--ignore-unmatch", "--", previous_path], check=False)
        stamp_env = datetime.now().astimezone().isoformat(timespec="seconds")
        env = {"GIT_AUTHOR_DATE": stamp_env, "GIT_COMMITTER_DATE": stamp_env}
        self._git(["commit", "--quiet", "-m", message], env_extra=env)
        sha = self._git(["rev-parse", "HEAD"]).stdout.strip()
        submission.git_commit = sha
        return sha

    # ---------- 黑名单：题目级永久屏蔽，写入仓库以便随数据一起迁移 ----------

    BLACKLIST_FILE = ".codetrace/blacklist.json"

    def blacklist_path(self) -> Path:
        return self.repo / ".codetrace" / "blacklist.json"

    def read_blacklist(self) -> list[dict[str, Any]]:
        self._ensure_repo()
        text = ""
        path = self.blacklist_path()
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
        elif self._has_commits():
            proc = self._git(["show", f"HEAD:{self.BLACKLIST_FILE}"], check=False)
            if proc.returncode == 0:
                text = proc.stdout
        if not text.strip():
            return []
        try:
            loaded = json.loads(text)
        except ValueError:
            return []
        items = loaded.get("items") if isinstance(loaded, dict) else loaded
        if not isinstance(items, list):
            return []
        cleaned: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            platform = str(item.get("platform") or "").strip()
            problem_id = str(item.get("problem_id") or "").strip()
            if not platform or not problem_id or (platform, problem_id) in seen:
                continue
            seen.add((platform, problem_id))
            cleaned.append(
                {
                    "platform": platform,
                    "problem_id": problem_id,
                    "problem_name": str(item.get("problem_name") or ""),
                    "note": str(item.get("note") or ""),
                    "added_at": str(item.get("added_at") or ""),
                }
            )
        return cleaned

    def write_blacklist(self, items: list[dict[str, Any]], note: str = "") -> str:
        self._ensure_repo()
        payload = {
            "kind": "blacklist",
            "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "items": items,
        }
        path = self.blacklist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        relative = path.relative_to(self.repo).as_posix()
        subject = f"blacklist: 更新黑名单 {len(items)} 项"
        meta = {"kind": "blacklist", "count": len(items), "path": relative}
        return self._commit_paths([relative], f"{subject}\n\n" + commit_body(meta, note), datetime.now())


    # ---------- 删除与回收站：追加式 tombstone，绝不改写历史 ----------

    def write_tombstone(self, action: str, items: list[dict[str, Any]], note: str = "") -> str:
        """Append a tombstone commit. `delete` hides submissions, `restore` brings them back."""
        if action not in ("delete", "restore"):
            raise ValueError("action 只能是 delete 或 restore")
        if not items:
            raise ValueError("没有需要处理的提交")
        self._ensure_repo()
        now = datetime.now().astimezone()
        target = self._tombstone_path(now, action, len(items))
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "kind": "tombstone",
            "action": action,
            "created_at": now.isoformat(timespec="seconds"),
            "note": note,
            "count": len(items),
            "items": items,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        relative = target.relative_to(self.repo).as_posix()
        word = "删除" if action == "delete" else "恢复"
        subject = f"{action}: 批量{word} {len(items)} 条提交"
        meta = {
            "kind": "tombstone",
            "action": action,
            "count": len(items),
            "path": relative,
            "note": note,
            "ids": [str(item.get("id") or "") for item in items[:50]],
        }
        return self._commit_paths([relative], f"{subject}\n\n" + commit_body(meta, note), now)

    def _tombstone_path(self, when: datetime, action: str, count: int) -> Path:
        stamp = when.strftime("%Y%m%d_%H%M%S")
        base = self.repo / ".codetrace" / "tombstones"
        target = base / f"{stamp}-{action}-{count}.json"
        # 同一秒内多次操作时追加序号，避免覆盖已有记录。
        serial = 1
        while target.exists():
            serial += 1
            target = base / f"{stamp}-{action}-{count}-{serial}.json"
        return target

    def tombstone_events(self) -> list[dict[str, Any]]:
        """Cheap scan of tombstone commits only (no per-commit tree walk)."""
        self._ensure_repo()
        if not self._has_commits():
            return []
        proc = self._git(["log", "--reverse", "--format=%H%x1f%aI%x1f%B%x1e"])
        events: list[dict[str, Any]] = []
        for chunk in proc.stdout.split("\x1e"):
            text = chunk.strip("\n")
            if not text.strip():
                continue
            parts = text.split("\x1f", 2)
            if len(parts) != 3:
                continue
            sha, stamp, body = (part.strip() for part in parts)
            meta = parse_commit_body(body) or {}
            if meta.get("kind") != "tombstone":
                continue
            path = str(meta.get("path") or "")
            payload: dict[str, Any] = {}
            if path:
                blob = self._git(["show", f"{sha}:{path}"], check=False)
                if blob.returncode == 0:
                    try:
                        loaded = json.loads(blob.stdout)
                        payload = loaded if isinstance(loaded, dict) else {}
                    except ValueError:
                        payload = {}
            items = payload.get("items")
            events.append(
                {
                    "sha": sha,
                    "at": stamp or payload.get("created_at") or "",
                    "action": str(payload.get("action") or meta.get("action") or "delete"),
                    "note": str(payload.get("note") or meta.get("note") or ""),
                    "items": items if isinstance(items, list) else [],
                }
            )
        return events

    def tombstone_state(self) -> dict[str, dict[str, Any]]:
        """Latest action per submission id. Only ids whose last action is `delete` remain hidden."""
        state: dict[str, dict[str, Any]] = {}
        for event in self.tombstone_events():
            for item in event["items"]:
                if not isinstance(item, dict):
                    continue
                sid = str(item.get("id") or "")
                if not sid:
                    continue
                if event["action"] == "delete":
                    state[sid] = {
                        # 历史重写后的合并墓碑会把原始删除时间放在条目里。
                        "deleted_at": str(item.get("deleted_at") or event["at"] or ""),
                        "commit": event["sha"],
                        "note": str(item.get("note") or event["note"] or ""),
                        "item": item,
                    }
                else:
                    state.pop(sid, None)
        return state

    # ---------- 历史重写：永久删除（回收站二次删除） ----------

    def rewrite_history(
        self,
        drop_ids: Iterable[str] = (),
        drop_pairs: Iterable[tuple[str, str]] = (),
        note: str = "",
    ) -> dict[str, Any]:
        """Rebuild the whole history without the given submissions.

        Every surviving commit is replayed with the same message and timestamp, but with
        the purged blobs removed from its tree. Afterwards the branch is moved to the new
        head, so a later sync/import of the same submission is archived again as new.
        Tombstone commits are dropped entirely: the caller re-writes the remaining trash
        state as one consolidated commit.
        """
        self._ensure_repo()
        ids = {str(item) for item in drop_ids if str(item)}
        pairs = {(str(pair[0]), str(pair[1])) for pair in drop_pairs if pair and pair[0] and pair[1]}
        records = self.list_commits()
        drop_paths: set[str] = set()
        keep: list[CommitRecord] = []
        dropped = 0
        for record in records:
            meta = record.meta
            kind = record.kind
            sid = str(meta.get("id") or "")
            platform = str(meta.get("platform") or "")
            hit = False
            if kind == "submission":
                hit = bool(sid) and (sid in ids or (platform, sid.rsplit(":", 1)[-1]) in pairs)
            elif kind == "fix":
                origin = str(meta.get("original_id") or "")
                hit = bool(origin) and (
                    origin in ids or (platform, origin.rsplit(":", 1)[-1]) in pairs
                )
            elif kind == "tombstone":
                # 墓碑本身要重建，否则删除记录会残留并挡住重新收录。
                hit = True
            if hit:
                drop_paths.update(record.paths)
                dropped += 1
                continue
            keep.append(record)
        if not keep:
            raise GitStoreError("历史重写失败：没有可保留的提交")
        if not dropped:
            return {
                "rewritten": False,
                "dropped": 0,
                "commits_before": len(records),
                "commits_after": len(records),
                "head": records[-1].sha if records else "",
            }

        index_file = self.repo / ".git" / "codetrace-rewrite.index"
        index_env = {"GIT_INDEX_FILE": str(index_file)}
        parent = ""
        new_head = ""
        created = 0
        try:
            for record in keep:
                self._git(["read-tree", f"{record.sha}^{{tree}}"], env_extra=index_env)
                for path in drop_paths:
                    self._git(["update-index", "--force-remove", "--", path], env_extra=index_env, check=False)
                tree = self._git(["write-tree"], env_extra=index_env).stdout.strip()
                stamp = record.committed_at.astimezone().isoformat(timespec="seconds")
                env = dict(index_env)
                env["GIT_AUTHOR_DATE"] = stamp
                env["GIT_COMMITTER_DATE"] = stamp
                args = ["commit-tree", tree]
                if parent:
                    args.extend(["-p", parent])
                args.extend(["-m", record.body or record.subject or "codetrace"])
                parent = self._git(args, env_extra=env).stdout.strip()
                new_head = parent
                created += 1
        finally:
            try:
                index_file.unlink()
            except OSError:
                pass

        if not new_head:
            raise GitStoreError("历史重写失败：未能生成新的提交")
        branch = self._git(["symbolic-ref", "--short", "HEAD"], check=False).stdout.strip()
        if branch:
            self._git(["update-ref", f"refs/heads/{branch}", new_head])
        else:
            self._git(["update-ref", "HEAD", new_head])
        # reset --hard 同时把被清除的源文件从工作目录删掉。
        self._git(["reset", "--hard", "--quiet", new_head])
        # 让被清除的 blob 尽快不可达（reflog 里默认还会留 90 天）。
        pruned = False
        try:
            self._git(["reflog", "expire", "--expire=now", "--all"], check=False)
            pruned = self._git(["gc", "--prune=now", "--quiet"], check=False).returncode == 0
        except GitStoreError:
            pruned = False
        return {
            "rewritten": True,
            "dropped": dropped,
            "commits_before": len(records),
            "commits_after": created,
            "head": new_head,
            "pruned": pruned,
            "note": note.strip(),
        }

    def read_commit(self, sha: str) -> CommitRecord | None:
        """Read a single commit plus the paths it introduced."""
        self._ensure_repo()
        proc = self._git(["show", "-s", "--format=%H%x1f%aI%x1f%B", "--no-patch", sha], check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        parts = proc.stdout.strip("\n").split("\x1f", 2)
        if len(parts) != 3:
            return None
        full_sha, stamp, body = (part.strip() for part in parts)
        names = self._git(["show", "--pretty=format:", "--name-only", "--no-renames", full_sha], check=False)
        paths = [line.strip() for line in names.stdout.splitlines() if line.strip()]
        return CommitRecord(
            sha=full_sha,
            committed_at=parse_datetime(stamp),
            subject=body.splitlines()[0] if body else "",
            body=body,
            meta=parse_commit_body(body) or {"kind": "unknown"},
            paths=paths,
        )

    def find_submission_commits(self, ids: Iterable[str]) -> dict[str, str]:
        """Locate the newest submission commit for each id in one `git log --grep` pass."""
        wanted = [sid for sid in dict.fromkeys(str(item) for item in ids) if sid]
        if not wanted:
            return {}
        self._ensure_repo()
        args = ["log", "--format=%H", "--fixed-strings"]
        for sid in wanted:
            args.extend(["--grep", f'"id": "{sid}"'])
        proc = self._git(args, check=False)
        if proc.returncode != 0:
            return {}
        found: dict[str, str] = {}
        for sha in (line.strip() for line in proc.stdout.splitlines()):
            if not sha:
                continue
            record = self.read_commit(sha)
            if not record or record.meta.get("kind") != "submission":
                continue
            sid = str(record.meta.get("id") or "")
            # `git log` 默认新到旧，首次命中即为该提交的最新版本。
            if sid in wanted and sid not in found:
                found[sid] = sha
        return found

    def list_commits(self) -> list[CommitRecord]:
        """Read the entire Git timeline and parse embedded metadata."""
        self._ensure_repo()
        if not self._has_commits():
            return []
        proc = self._git(["log", "--reverse", "--format=%H%x1f%aI%x1f%B%x1e"])
        chunks = [chunk for chunk in proc.stdout.split("\x1e") if chunk.strip()]
        records: list[CommitRecord] = []
        for chunk in chunks:
            parts = chunk.strip("\n").split("\x1f", 2)
            if len(parts) != 3:
                continue
            sha, stamp, body = parts
            subject = body.strip().splitlines()[0] if body.strip() else ""
            meta = parse_commit_body(body) or {"kind": "unknown"}
            names = self._git(
                ["show", "--pretty=format:", "--name-only", "--no-renames", sha.strip()]
            ).stdout
            paths = [line.strip() for line in names.splitlines() if line.strip()]
            records.append(
                CommitRecord(
                    sha=sha.strip(),
                    committed_at=parse_datetime(stamp),
                    subject=subject,
                    body=body.strip(),
                    meta=meta,
                    paths=paths,
                )
            )
        return records

    def read_blob(self, commit: str, path: str) -> str:
        self._ensure_repo()
        proc = self._git(["show", f"{commit}:{path}"], check=False)
        if proc.returncode != 0:
            raise GitStoreError(f"无法读取 {commit}:{path}")
        return proc.stdout

    def read_submission_source(self, record: CommitRecord) -> str:
        meta = record.meta
        path = str(meta.get("source_path") or "")
        if not path or path not in record.paths:
            return ""
        if not meta.get("source_available", True):
            return ""
        try:
            return self.read_blob(record.sha, path)
        except GitStoreError:
            return ""

    def diff_blobs(self, left_sha: str, left_path: str, right_sha: str, right_path: str) -> str:
        if not left_sha or not right_sha or not left_path or not right_path:
            return ""
        self._ensure_repo()
        proc = self._git(
            [
                "diff",
                "--no-color",
                "--unified=3",
                f"{left_sha}:{left_path}",
                f"{right_sha}:{right_path}",
            ],
            check=False,
        )
        if proc.returncode in (0, 1):
            return proc.stdout
        return ""


__all__ = ["GitStore", "GitStoreError", "CommitRecord"]
