import asyncio
import time

from app.adapters.base import AsyncRateLimiter
from app.adapters.luogu import LuoguAdapter
from app.analysis.patch import PatchError, make_unified_diff, validate_patch
from app.config import Settings
from app.db import IndexDB
from app.gitstore import GitStore
from app.models import Submission, normalize_verdict, parse_datetime


def make_submission(sid: str, verdict: str, code: str, minutes: int = 0) -> Submission:
    from datetime import timedelta

    base = parse_datetime("2025-03-01T10:00:00+00:00")
    return Submission(
        id=f"cf:{sid}",
        platform="codeforces",
        problem_id="1000A",
        problem_name="Demo Problem",
        language="Python 3",
        source_code=code,
        verdict=verdict,
        submitted_at=base + timedelta(minutes=minutes),
        tags=["math"],
        raw={"native_id": sid},
    )


def test_verdict_and_datetime_normalization():
    assert normalize_verdict("OK") == "AC"
    assert normalize_verdict("WRONG_ANSWER") == "WA"
    assert normalize_verdict("weird") == "UNKNOWN"
    assert parse_datetime("2025-01-01T00:00:00Z").tzinfo is not None


def test_gitstore_archive_reindex_and_diff(tmp_path):
    cfg = Settings(data_dir=tmp_path / "data")
    store, db = GitStore(cfg), IndexDB(cfg)
    first = make_submission("1", "WA", "print(1)\n", 0)
    second = make_submission("2", "AC", "print(2)\n", 5)
    store.archive_submission(first)
    store.archive_submission(second)
    db.upsert(first)
    db.upsert(second)

    commits = store.list_commits()
    assert len([c for c in commits if c.kind == "submission"]) == 2
    assert any('"problem_id": "1000A"' in c.body for c in commits)
    assert db.count() == 2
    assert len(db.all_for_problem("codeforces", "1000A")) == 2

    rebuilt = db.rebuild_from_git(store)
    assert rebuilt["submissions_rebuilt"] == 2
    assert db.get("cf:2").source_code == "print(2)\n"
    diff = store.diff_blobs(
        first.git_commit, first.raw["source_path"], second.git_commit, second.raw["source_path"]
    )
    assert "-print(1)" in diff and "+print(2)" in diff


def test_patch_validation_unified_and_search_replace():
    original = "a = 1\nprint(a)\n"
    target = "a = 2\nprint(a)\n"
    patch = make_unified_diff(original, target, "Python 3")
    validated = validate_patch(original, patch, "Python 3")
    assert validated.fmt == "unified"
    assert validated.patched_source == target

    fenced = "```diff\n" + patch + "```"
    assert validate_patch(original, fenced, "Python 3").patched_source == target

    sr = """*** BEGIN SEARCH
a = 1
*** END SEARCH
*** BEGIN REPLACE
a = 3
*** END REPLACE
"""
    assert validate_patch(original, sr, "Python 3").patched_source == "a = 3\nprint(a)\n"
    try:
        validate_patch(original, "not a patch", "Python 3")
    except PatchError:
        pass
    else:
        raise AssertionError("invalid patch should be rejected")


def test_rate_limiter_is_serial():
    async def run():
        limiter = AsyncRateLimiter(0.1)
        start = time.monotonic()
        await limiter.acquire()
        await limiter.acquire()
        assert time.monotonic() - start >= 0.09

    asyncio.run(run())


def test_luogu_adapter_is_receive_only():
    adapter = LuoguAdapter()
    try:
        asyncio.run(adapter.fetch_submissions("someone"))
    except Exception as exc:
        assert "不支持服务端抓取" in str(exc)
    else:
        raise AssertionError("Luogu adapter must not fetch remotely")
    submission = adapter.from_extension(
        {
            "problem_id": "P1001",
            "problem_name": "A+B Problem",
            "language": "C++14",
            "source_code": "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b;}\n",
            "verdict": "AC",
            "submission_id": "123456",
        }
    )
    assert submission.platform == "luogu" and submission.id == "luogu:123456"


def test_archive_without_source_uses_metadata_sidecar(tmp_path):
    cfg = Settings(data_dir=tmp_path / "data")
    store = GitStore(cfg)
    submission = make_submission("9", "WA", "", 0)
    store.archive_submission(submission)
    assert submission.raw["source_path"].endswith(".meta.json")
    record = [record for record in store.list_commits() if record.kind == "submission"][0]
    assert record.meta["source_available"] is False


def test_bundled_git_is_preferred_for_portable_folder(tmp_path, monkeypatch):
    """A folder carried to a new device must work without a system-wide git."""
    import app.config as config

    bundled = tmp_path / "portable" / "git" / "cmd" / "git.exe"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("fake", encoding="utf-8")
    monkeypatch.setattr(config, "is_frozen", lambda: True)
    monkeypatch.setattr(config.sys, "executable", str(tmp_path / "CodeTrace.exe"))
    monkeypatch.setattr(config.shutil, "which", lambda name: None)
    monkeypatch.delenv("CODETRACE_HOME", raising=False)
    assert config.find_git() == str(bundled)
    assert config.app_base_dir() == tmp_path
    (tmp_path / "data").mkdir()
    assert config.resolve_data_dir() == tmp_path / "data"


def test_metadata_only_submission_can_be_upgraded_with_source(tmp_path):
    from app.service import CodeTraceService

    svc = CodeTraceService(Settings(data_dir=tmp_path / "data"))
    first = make_submission("77", "WA", "", 0)
    assert svc.archive(first, dedupe="id")["status"] == "archived"
    upgraded = make_submission("77", "WA", "print(42)\n", 0)
    result = svc.archive(upgraded, dedupe="id")
    assert result["status"] == "upgraded"
    assert svc.db.get("cf:77").source_code == "print(42)\n"
    records = [r for r in svc.store.list_commits() if r.kind == "submission"]
    assert len(records) == 2
    assert any(r.meta.get("source_available") is False for r in records)
    assert any(r.meta.get("source_available") is True for r in records)
