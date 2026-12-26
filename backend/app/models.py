"""Domain models and normalization helpers."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

from .config import META_BEGIN, META_END

VERDICTS = {"AC", "WA", "RE", "CE", "PE", "TLE", "MLE", "OLE", "PARTIAL", "UNKNOWN"}

# 判题结果的可读中文名与标签，用于醒目展示与快速检索（尤其 CE / TLE 这类问题提交）。
VERDICT_LABELS: dict[str, str] = {
    "AC": "通过",
    "WA": "答案错误",
    "RE": "运行错误",
    "CE": "编译错误",
    "PE": "格式错误",
    "TLE": "超时",
    "MLE": "内存超限",
    "OLE": "输出超限",
    "PARTIAL": "部分通过",
    "UNKNOWN": "未知结果",
}

# 自动标签：为每个判题结果派生一个可检索的中文标签（不再重复加英文缩写，
# 例如 TLE 只打「超时」、不再同时打「TLE」，避免同类标签冗余）。
# 仅对问题提交（非 AC）自动打标签，避免 AC 提交都挂一个相同标签造成噪音。
AUTO_VERDICT_TAGS: dict[str, list[str]] = {
    "AC": [],
    "WA": ["答案错误"],
    "RE": ["运行错误"],
    "CE": ["编译错误"],
    "PE": ["格式错误"],
    "TLE": ["超时"],
    "MLE": ["内存超限"],
    "OLE": ["输出超限"],
    "PARTIAL": ["部分通过"],
    "UNKNOWN": [],
}


def verdict_tags(verdict: str) -> list[str]:
    """Return auto-derived searchable tags for a normalized verdict."""
    return list(AUTO_VERDICT_TAGS.get(str(verdict or "").upper(), []))


def merge_tags(
    problem_tags: Iterable[Any] | None,
    custom_tags: Iterable[Any] | None = None,
    verdict: str = "",
) -> list[str]:
    """Combine problem tags, user custom tags and auto verdict tags, deduped in order."""
    out: list[str] = []
    seen: set[str] = set()
    for group in (problem_tags or [], custom_tags or [], verdict_tags(verdict)):
        for raw in group or []:
            tag = str(raw or "").strip()
            if not tag or tag in seen:
                continue
            seen.add(tag)
            out.append(tag)
    return out


_VERDICT_MAP = {
    "OK": "AC",
    "ACCEPTED": "AC",
    "AC": "AC",
    "WRONG_ANSWER": "WA",
    "WA": "WA",
    "RUNTIME_ERROR": "RE",
    "RE": "RE",
    "COMPILATION_ERROR": "CE",
    "CE": "CE",
    "PRESENTATION_ERROR": "PE",
    "PE": "PE",
    "TIME_LIMIT_EXCEEDED": "TLE",
    "TLE": "TLE",
    "MEMORY_LIMIT_EXCEEDED": "MLE",
    "MLE": "MLE",
    "OUTPUT_LIMIT_EXCEEDED": "OLE",
    "OLE": "OLE",
    "PARTIAL": "PARTIAL",
    "CHALLENGED": "WA",
    "SKIPPED": "UNKNOWN",
    "TESTING": "UNKNOWN",
    "PENDING": "UNKNOWN",
    # 中文判题结果（洛谷等页面/扩展推送）
    "通过": "AC", "已通过": "AC",
    "答案错误": "WA", "错误": "WA",
    "编译错误": "CE", "编译失败": "CE", "编译出错": "CE",
    "运行错误": "RE", "运行时错误": "RE",
    "格式错误": "PE",
    "时间超限": "TLE", "超时": "TLE",
    "内存超限": "MLE", "内存超出": "MLE",
    "输出超限": "OLE",
    "部分通过": "PARTIAL",
}

_LANGUAGE_EXT = (
    ("python", "py"),
    ("pypy", "py"),
    ("c++", "cpp"),
    ("g++", "cpp"),
    ("clang++", "cpp"),
    ("gnu c++", "cpp"),
    ("c#", "cs"),
    ("java", "java"),
    ("kotlin", "kt"),
    ("go", "go"),
    ("golang", "go"),
    ("rust", "rs"),
    ("javascript", "js"),
    ("node", "js"),
    ("typescript", "ts"),
    ("ruby", "rb"),
    ("php", "php"),
    ("perl", "pl"),
    ("scala", "scala"),
    ("haskell", "hs"),
    ("pascal", "pas"),
)

_EXT_FALLBACK = ".txt"

# 平台别名统一到同一套名字/前缀，避免同一提交出现 cf: 与 codeforces: 两份。
_PLATFORM_ALIASES = {
    "cf": "codeforces",
    "codeforces.com": "codeforces",
    "www.codeforces.com": "codeforces",
    "www.luogu.com.cn": "luogu",
    "luogu.com.cn": "luogu",
}
_ID_PREFIX = {"codeforces": "cf"}


def normalize_platform(value: Any) -> str:
    text = str(value or "").strip().lower()
    return _PLATFORM_ALIASES.get(text, text)


def canonical_submission_id(platform: str, native_id: str, given_id: str = "") -> str:
    """Pick one id namespace per platform so re-imports dedupe instead of duplicating."""
    platform = normalize_platform(platform)
    prefix = _ID_PREFIX.get(platform, platform)
    if given_id:
        head, sep, _rest = given_id.partition(":")
        if sep:
            if normalize_platform(head) == platform:
                return f"{prefix}:{given_id.rsplit(':', 1)[-1]}"
            return given_id
    return f"{prefix}:{native_id}" if native_id else ""



def normalize_verdict(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    text = str(value).strip().upper().replace("-", "_").replace(" ", "_")
    return _VERDICT_MAP.get(text, text if text in VERDICTS else "UNKNOWN")


def extension_for_language(language: str | None) -> str:
    text = (language or "").lower().strip()
    for needle, ext in _LANGUAGE_EXT:
        if needle in text:
            return ext
    return _EXT_FALLBACK.lstrip(".")


def source_hash(source: str) -> str:
    # Normalize line endings only; whitespace inside lines is meaningful in code.
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8", "replace")).hexdigest()


def parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return datetime.now(timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def safe_component(value: str, fallback: str = "unknown") -> str:
    text = re.sub(r"[^\w.\-]+", "_", str(value or "").strip(), flags=re.UNICODE)
    return text.strip("._-") or fallback


@dataclass(slots=True)
class Submission:
    id: str
    platform: str
    problem_id: str
    problem_name: str
    language: str
    source_code: str
    verdict: str
    submitted_at: datetime
    tags: list[str] = field(default_factory=list)
    custom_tags: list[str] = field(default_factory=list)
    git_commit: str | None = None
    raw_verdict: str | None = None
    duration_ms: int | None = None
    memory_bytes: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    # 收藏前采集并记录的界面统计快照（测试点分布、分数、评测状态等）。
    # 随 Git meta 落盘，约束「先统计后收藏」且按提交 ID 唯一，避免重复统计或漏统。
    stats: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.verdict = normalize_verdict(self.verdict)
        if isinstance(self.submitted_at, str):
            self.submitted_at = parse_datetime(self.submitted_at)
        self.tags = [str(tag) for tag in (self.tags or [])]
        self.custom_tags = [str(tag).strip() for tag in (self.custom_tags or []) if str(tag).strip()]
        self.stats = dict(self.stats or {})

    @property
    def source_available(self) -> bool:
        return bool(self.source_code.strip())

    @property
    def all_tags(self) -> list[str]:
        """Problem tags + user custom tags + auto verdict tags, deduped."""
        return merge_tags(self.tags, self.custom_tags, self.verdict)

    @property
    def import_hash(self) -> str:
        return source_hash(self.source_code)

    def to_meta(self, source_path: str) -> dict[str, Any]:
        return {
            "kind": "submission",
            "id": self.id,
            "platform": self.platform,
            "problem_id": self.problem_id,
            "problem_name": self.problem_name,
            "language": self.language,
            "verdict": self.verdict,
            "raw_verdict": self.raw_verdict or self.verdict,
            "submitted_at": self.submitted_at.isoformat(),
            "tags": self.tags,
            "custom_tags": self.custom_tags,
            "verdict_tags": verdict_tags(self.verdict),
            "source_path": source_path,
            "source_available": self.source_available,
            "duration_ms": self.duration_ms,
            "memory_bytes": self.memory_bytes,
            "import_hash": self.import_hash,
            "stats": self.stats,
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["submitted_at"] = self.submitted_at.isoformat()
        data["verdict"] = self.verdict
        data["verdict_label"] = VERDICT_LABELS.get(self.verdict, self.verdict)
        data["verdict_tags"] = verdict_tags(self.verdict)
        data["all_tags"] = self.all_tags
        return data


def commit_body(meta: dict[str, Any], note: str | None = None) -> str:
    lines = [note.strip()] if note and note.strip() else []
    lines.extend([
        "",
        META_BEGIN,
        json.dumps(meta, ensure_ascii=False, sort_keys=True),
        META_END,
        "",
    ])
    return "\n".join(lines)


def parse_commit_body(body: str) -> dict[str, Any] | None:
    if META_BEGIN not in body or META_END not in body:
        return None
    payload = body.split(META_BEGIN, 1)[1].split(META_END, 1)[0].strip()
    try:
        meta = json.loads(payload)
    except Exception:
        return None
    return meta if isinstance(meta, dict) else None


def iter_submissions(values: Iterable[dict[str, Any]]) -> list[Submission]:
    return [Submission(**value) for value in values]
