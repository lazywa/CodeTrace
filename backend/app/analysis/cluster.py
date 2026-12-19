"""Level-1 analysis: verdict patterns across attempts, tags and time."""

from __future__ import annotations

from collections import Counter
from typing import Any

from ..db import IndexDB
from ..models import Submission

_VERDICT_SCORE = {"AC": 6, "WA": 4, "RE": 3, "TLE": 2, "MLE": 2, "CE": 1, "PE": 1, "OLE": 1, "PARTIAL": 5}


def verdict_chain(submission: Submission, history: list[Submission]) -> dict[str, Any]:
    chain = [
        {
            "id": item.id,
            "attempt": idx + 1,
            "verdict": item.verdict,
            "submitted_at": item.submitted_at.isoformat(),
            "language": item.language,
            "git_commit": item.git_commit,
            "is_current": item.id == submission.id,
        }
        for idx, item in enumerate(history)
    ]
    transitions = []
    for prev, cur in zip(chain, chain[1:]):
        transitions.append(
            {
                "from": prev["verdict"],
                "to": cur["verdict"],
                "text": _transition_text(prev["verdict"], cur["verdict"]),
            }
        )
    counts = Counter(item.verdict for item in history)
    return {
        "problem": {
            "platform": submission.platform,
            "problem_id": submission.problem_id,
            "problem_name": submission.problem_name,
            "tags": submission.tags,
        },
        "attempt_count": len(history),
        "chain": chain,
        "transitions": transitions,
        "verdict_counts": dict(counts),
        "best_score": max((_VERDICT_SCORE.get(item.verdict, 0) for item in history), default=0),
        "summary": _summary(submission, history, counts),
    }


def _transition_text(prev: str, cur: str) -> str:
    pairs = {
        ("WA", "AC"): "边界或逻辑修正后通过",
        ("TLE", "AC"): "复杂度或数据结构调整后通过",
        ("RE", "AC"): "崩溃问题已修复",
        ("CE", "AC"): "编译问题已修复",
        ("AC", "WA"): "通过版本之后出现退化，优先对比两次代码",
        ("WA", "WA"): "仍在同类错误上反复，建议检查边界与输出格式",
        ("WA", "TLE"): "正确性改善但性能成为瓶颈",
        ("TLE", "WA"): "性能优化后引入正确性问题",
    }
    return pairs.get((prev, cur), f"verdict 从 {prev} 变为 {cur}")


def _summary(submission: Submission, history: list[Submission], counts: Counter[str]) -> str:
    if not history:
        return "没有同一题目的历史提交"
    if submission.verdict == "AC":
        return "该题已通过，本次分析主要用于复盘"
    repeats = counts.get(submission.verdict, 0)
    if repeats >= 3:
        return f"同一题已连续出现 {repeats} 次 {submission.verdict}，属于高频失败模式"
    if counts.get("AC"):
        return "本题曾通过，优先对比当前代码与最近一次 AC 版本"
    if counts.get("TLE", 0) >= 2:
        return "多次 TLE，复杂度或数据结构值得优先排查"
    return f"当前 verdict 为 {submission.verdict}，共 {len(history)} 次尝试"


def tag_pressure(db: IndexDB, submission: Submission) -> dict[str, Any]:
    stats = {row["tag"]: row for row in db.stats().get("tag_stats", [])}
    relevant = [
        stats[tag]
        for tag in submission.tags
        if tag in stats
    ]
    relevant.sort(key=lambda row: row["fail_rate"], reverse=True)
    return {
        "tags": [item["tag"] for item in relevant],
        "rows": relevant,
        "note": "基于本地仓库中同标签的历史提交统计" if relevant else "该题没有可用标签统计",
    }


def analyze(db: IndexDB, submission: Submission) -> dict[str, Any]:
    history = db.all_for_problem(submission.platform, submission.problem_id)
    return {
        "verdict_cluster": verdict_chain(submission, history),
        "tag_pressure": tag_pressure(db, submission),
    }
