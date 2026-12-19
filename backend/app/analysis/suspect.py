"""Level-2 analysis: heuristic, language-aware suspicious code regions."""

from __future__ import annotations

import re
from typing import Any

from ..models import Submission

_RULE_ORDER = {"output": 0, "boundary": 1, "overflow": 2, "index": 3, "recursion": 4, "complexity": 5}


def _regions(lines: list[str], pattern: str, kind: str, hint: str, confidence: float, verdicts: set[str]) -> list[dict[str, Any]]:
    regex = re.compile(pattern, re.IGNORECASE)
    result = []
    for idx, line in enumerate(lines, 1):
        if regex.search(line):
            result.append(
                {
                    "start_line": max(1, idx - 1),
                    "end_line": min(len(lines), idx + 1),
                    "kind": kind,
                    "confidence": confidence,
                    "hint": hint,
                    "snippet": line.strip()[:200],
                }
            )
    return result if (not verdicts or verdicts & {"AC", "WA", "RE", "TLE", "CE"}) else []


def _cpp_regions(lines: list[str], verdict: str) -> list[dict[str, Any]]:
    text = "\n".join(lines)
    found: list[dict[str, Any]] = []
    if verdict in {"WA", "UNKNOWN", "PARTIAL"}:
        found += _regions(lines, r"\bcout\s*<<|printf\s*\(", "output", "检查输出格式、空格与换行", 0.55, {"WA"})
        found += _regions(lines, r"\b(int|long)\b(?![^\n]*long long)", "overflow", "int 可能溢出，考虑 long long", 0.45, {"WA"})
        found += _regions(lines, r"%[a-zA-Z]", "output", "核对 printf 格式符与变量类型", 0.5, {"WA"})
        if "endl" not in text and "cout" in text:
            found.append({"start_line": 1, "end_line": len(lines), "kind": "output", "confidence": 0.35,
                          "hint": "cout 未使用 endl/'\\n'，确认程序末尾是否输出换行", "snippet": ""})
    if verdict == "RE":
        found += _regions(lines, r"\[[^\]]+\]|\[\s*[a-zA-Z_]\w*\s*\]", "index", "检查数组下标是否越界", 0.6, {"RE"})
        found += _regions(lines, r"->|\*\s*[a-zA-Z_]\w*", "index", "检查指针是否可能为空", 0.4, {"RE"})
        found += _regions(lines, r"/\s*(?![/*])", "boundary", "检查除数是否可能为零", 0.5, {"RE"})
    if verdict == "TLE":
        depth = 0
        for idx, line in enumerate(lines, 1):
            if re.search(r"\b(for|while)\s*\(", line):
                depth += 1
                if depth >= 3:
                    found.append({"start_line": max(1, idx - 2), "end_line": min(len(lines), idx + 2),
                                  "kind": "complexity", "confidence": 0.72,
                                  "hint": f"检测到约 {depth} 层循环嵌套，考虑降复杂度或提前剪枝",
                                  "snippet": line.strip()[:200]})
            else:
                depth = max(0, depth - 1) if "}" in line else depth
        found += _regions(lines, r"\bsort\s*\(|\bvector\b", "complexity", "确认数据结构与算法复杂度是否匹配数据范围", 0.3, {"TLE"})
    if verdict == "CE":
        found += _regions(lines, r"#include|using namespace|int main", "compile", "检查头文件与声明是否完整", 0.25, {"CE"})
    return found


def _python_regions(lines: list[str], verdict: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if verdict in {"WA", "UNKNOWN", "PARTIAL"}:
        found += _regions(lines, r"\bprint\s*\(", "output", "检查 print 的分隔符、结尾换行与输出顺序", 0.5, {"WA"})
        found += _regions(lines, r"\bint\s*\(", "overflow", "Python int 无溢出，但需确认输入转 int 的范围语义", 0.25, {"WA"})
        found += _regions(lines, r"\[\s*:\s*\]|\[\s*[^:]+\s*:\s*[^]]+\]", "boundary", "检查切片边界是否漏掉元素", 0.4, {"WA"})
    if verdict == "RE":
        found += _regions(lines, r"\[[^\]]+\]", "index", "检查列表下标是否越界", 0.6, {"RE"})
        found += _regions(lines, r"/\s*(?![/])|//", "boundary", "检查除零或整除语义", 0.45, {"RE"})
        found += _regions(lines, r"\bdef\s+\w+\s*\([^)]*\)\s*:", "recursion", "递归函数缺少终止条件或记忆化时可能爆栈", 0.3, {"RE"})
    if verdict == "TLE":
        depth = 0
        for idx, line in enumerate(lines, 1):
            stripped = line.strip()
            if re.match(r"^(for|while)\b", stripped):
                depth += 1
                if depth >= 3:
                    found.append({"start_line": max(1, idx - 2), "end_line": min(len(lines), idx + 2),
                                  "kind": "complexity", "confidence": 0.75,
                                  "hint": f"约 {depth} 层循环嵌套，考虑预处理、二分或哈希",
                                  "snippet": stripped[:200]})
            elif stripped.startswith(("if ", "else", "return", "break", "continue")) and depth:
                pass
            elif stripped and not stripped.startswith("#") and "}" not in stripped:
                depth = max(0, depth - 1)
        found += _regions(lines, r"input\s*\(\s*\)\s*\)", "complexity", "input() 重复读取较慢，建议 sys.stdin.buffer.read", 0.35, {"TLE"})
    return found


def _generic_regions(lines: list[str], verdict: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if verdict in {"WA", "UNKNOWN"}:
        found += _regions(lines, r"print|cout|printf|Console\.Write", "output", "检查输出格式", 0.45, {"WA"})
        found += _regions(lines, r"\bint\b", "overflow", "确认整数范围", 0.3, {"WA"})
    if verdict == "TLE":
        found += _regions(lines, r"for\s*\(|while\s*\(|\bfor\b|\bwhile\b", "complexity", "检查循环嵌套与复杂度", 0.5, {"TLE"})
    return found


def _dedupe(regions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[int, int, str]] = set()
    result = []
    for region in sorted(regions, key=lambda r: (r["start_line"], _RULE_ORDER.get(r["kind"], 99))):
        key = (region["start_line"], region["end_line"], region["kind"])
        if key in seen:
            continue
        seen.add(key)
        result.append(region)
    return result[:30]


def scan_suspects(submission: Submission, stderr: str = "") -> dict[str, Any]:
    source = submission.source_code
    if not source.strip():
        return {
            "available": False,
            "reason": "没有源码（同步时未抓取或扩展未提供），无法做代码级定位",
            "suspect_regions": [],
            "stderr_context": [],
        }
    lines = source.splitlines()
    lang = submission.language.lower()
    if "python" in lang or "pypy" in lang:
        found = _python_regions(lines, submission.verdict)
    elif "c++" in lang or "g++" in lang or "clang" in lang or lang.endswith(".cpp"):
        found = _cpp_regions(lines, submission.verdict)
    else:
        found = _generic_regions(lines, submission.verdict)
    tail = [line for line in (stderr or "").splitlines() if line.strip()][-20:]
    return {
        "available": True,
        "verdict": submission.verdict,
        "language": submission.language,
        "line_count": len(lines),
        "suspect_regions": _dedupe(found),
        "stderr_context": tail,
        "reason": "静态启发式规则，仅作定位线索，不等于确定原因",
    }
