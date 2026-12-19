"""Unified-diff generation and safe, reversible patch validation."""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models import extension_for_language


class PatchError(ValueError):
    pass


@dataclass(slots=True)
class ValidatedPatch:
    patch: str
    fmt: str
    patched_source: str
    original_source: str
    warnings: list[str]


_FENCE_RE = re.compile(r"^\s*```(?:diff|patch|unified)?\s*\n", re.IGNORECASE)


def make_unified_diff(source: str, target: str, language: str) -> str:
    ext = extension_for_language(language)
    old_lines = source.splitlines(keepends=True)
    new_lines = target.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    diff = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/solution.{ext}",
            tofile=f"b/solution.{ext}",
            n=3,
        )
    )
    if not diff:
        raise PatchError("候选版本与当前源码完全相同，没有可生成的补丁")
    return "".join(diff)


def normalize_patch(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise PatchError("补丁内容为空")
    patch = text.replace("\r\n", "\n").strip("\n")
    patch = _FENCE_RE.sub("", patch)
    if patch.rstrip().endswith("```"):
        patch = patch.rstrip()[:-3].rstrip()
    if "*** BEGIN SEARCH" not in patch:
        lines = patch.splitlines()
        start = 0
        for idx, line in enumerate(lines):
            if line.startswith(("--- ", "diff --git ", "@@ ")):
                start = idx
                break
        patch = "\n".join(lines[start:]).strip()
    if not patch:
        raise PatchError("从模型输出中未能提取补丁")
    return patch + "\n"


def _git_in_temp(args: list[str], cwd: Path, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C.UTF-8"
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise PatchError(f"补丁验证需要 git：{exc}") from exc


def _rewrite_single_file_headers(patch: str, ext: str) -> str:
    name = f"solution.{ext}"
    rewritten: list[str] = []
    seen_diff_git = False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            seen_diff_git = True
            parts = line.split()
            if len(parts) != 4:
                raise PatchError("diff --git 头格式不正确")
            line = f"diff --git a/{name} b/{name}"
        elif line.startswith("--- "):
            target = line[4:].strip()
            if target != "/dev/null" and not target.startswith("a/"):
                target = f"a/{name}"
            line = f"--- {target}"
        elif line.startswith("+++ "):
            target = line[4:].strip()
            if target != "/dev/null" and not target.startswith("b/"):
                target = f"b/{name}"
            line = f"+++ {target}"
        rewritten.append(line)
    if seen_diff_git:
        for line in rewritten[:3]:
            if line.startswith("index "):
                continue
        # Keep the original header order; git apply accepts both forms.
    header_paths = [line for line in rewritten if line.startswith(("--- ", "+++ "))]
    if len(header_paths) > 2:
        raise PatchError("补丁涉及多个文件，拒绝应用")
    return "\n".join(rewritten) + "\n"


def _apply_unified(original: str, patch: str, ext: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    patch = _rewrite_single_file_headers(patch, ext)
    if "@@" not in patch:
        raise PatchError("unified diff 中缺少 @@ hunk 头")
    with tempfile.TemporaryDirectory(prefix="codetrace-patch-") as tmp:
        root = Path(tmp)
        filename = f"solution.{ext}"
        work = original if original.endswith("\n") or not original else original + "\n"
        if work != original:
            warnings.append("原文件末尾缺少换行，验证时已补 newline")
        (root / filename).write_text(work, encoding="utf-8", newline="")
        (root / "candidate.patch").write_text(patch, encoding="utf-8", newline="")
        check = _git_in_temp(["apply", "--check", "--whitespace=nowarn", "candidate.patch"], root)
        if check.returncode != 0:
            detail = (check.stderr or check.stdout).strip()
            raise PatchError(f"git apply --check 未通过：{detail[:800]}")
        applied = _git_in_temp(["apply", "--whitespace=nowarn", "candidate.patch"], root)
        if applied.returncode != 0:
            detail = (applied.stderr or applied.stdout).strip()
            raise PatchError(f"git apply 应用失败：{detail[:800]}")
        return (root / filename).read_text(encoding="utf-8"), warnings


def apply_search_replace(original: str, patch: str) -> tuple[str, list[str]]:
    pattern = re.compile(
        r"\*\*\* BEGIN SEARCH\s*\n(.*?)\*\*\* END SEARCH\s*\n\*\*\* BEGIN REPLACE\s*\n(.*?)\*\*\* END REPLACE",
        re.DOTALL,
    )
    blocks = pattern.findall(patch)
    if not blocks:
        raise PatchError("search/replace 补丁格式不正确")
    result = original.replace("\r\n", "\n")
    warnings = []
    if "\r\n" in original:
        warnings.append("源文件 CRLF 行尾已按 LF 处理")
    for search, replace in blocks:
        needle = search.rstrip("\n")
        if not needle.strip():
            raise PatchError("search/replace 的搜索块为空")
        count = result.count(needle)
        if count != 1:
            raise PatchError(f"search/replace 搜索块匹配 {count} 处，需要恰好 1 处")
        result = result.replace(needle, replace.rstrip("\n"), 1)
    return result, warnings


def validate_patch(original: str, patch_text: str, language: str) -> ValidatedPatch:
    patch = normalize_patch(patch_text)
    ext = extension_for_language(language)
    if "*** BEGIN SEARCH" in patch:
        patched, warnings = apply_search_replace(original, patch)
        if patched == original:
            raise PatchError("补丁没有产生任何代码变化")
        return ValidatedPatch(patch, "search-replace", patched, original, warnings)
    patched, warnings = _apply_unified(original, patch, ext)
    if patched == original:
        raise PatchError("补丁没有产生任何代码变化")
    return ValidatedPatch(patch, "unified", patched, original, warnings)


def validate_patch_with_fallback(
    original: str,
    patch_text: str,
    language: str,
    fallback_patch: str | None = None,
) -> ValidatedPatch:
    try:
        return validate_patch(original, patch_text, language)
    except PatchError as primary:
        if fallback_patch and "*** BEGIN SEARCH" in fallback_patch:
            return validate_patch(original, fallback_patch, language)
        raise primary
