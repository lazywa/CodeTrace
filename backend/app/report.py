"""Review report exporters: Markdown and dependency-free printable HTML."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any


def _summary(data: dict[str, Any]) -> str:
    analysis = data.get("analysis") or {}
    patch = data.get("patch_result") or {}
    sandbox = data.get("sandbox_result") or {}
    if not analysis:
        return "这条提交还没有复盘记录；先生成分析再导出报告。"
    parts = []
    cluster = data.get("verdict_cluster") or {}
    if cluster.get("summary"):
        parts.append(cluster["summary"])
    if patch.get("validated"):
        parts.append(f"已生成并预验证 {patch.get('format', 'diff')} 补丁（来源：{patch.get('provider')}）")
    else:
        parts.append("尚未生成通过预验证的补丁")
    if sandbox:
        if sandbox.get("verified_full"):
            parts.append("自备样例全部通过，但未覆盖完整测试数据")
        elif sandbox.get("sample_count", 0) > 0:
            parts.append("样例未全部通过，补丁仍需人工检查")
        else:
            parts.append("没有样例，仅完成编译检查")
    else:
        parts.append("尚未进行沙箱验证")
    return "；".join(parts) + "。"


def _next_steps(data: dict[str, Any]) -> list[str]:
    patch = data.get("patch_result") or {}
    sandbox = data.get("sandbox_result") or {}
    if not data.get("analysis"):
        return ["打开复盘页，点击「生成分析」", "补充该题样例后再做沙箱验证"]
    steps = []
    if not patch.get("validated"):
        steps.append("生成补丁并确认 git apply --check 通过")
    if not sandbox:
        steps.append("运行修复前后沙箱对照")
    elif not sandbox.get("verified_full"):
        steps.append("补充更多样例或人工检查未通过的用例")
    if patch.get("patch_applied"):
        steps.append(f"补丁已落地（{patch.get('fix_commit')}），由你决定是否提交回 OJ")
    else:
        steps.append("逐块审查 diff，确认后应用为本地 fix commit")
    return steps


def build_markdown(data: dict[str, Any]) -> str:
    sub = data["submission"]
    cluster = data.get("verdict_cluster") or {}
    tag_pressure = data.get("tag_pressure") or {}
    suspects = data.get("suspect_result") or {}
    patch = data.get("patch_result") or {}
    sandbox = data.get("sandbox_result") or {}
    lines: list[str] = []
    lines.append(f"# CodeTrace 复盘报告 · {sub['platform']}/{sub['problem_id']}")
    lines.append("")
    lines.append(f"- 题目：{sub.get('problem_name') or sub['problem_id']}")
    lines.append(f"- 平台：{sub['platform']}")
    lines.append(f"- 提交 ID：{sub['id']}")
    lines.append(f"- verdict：{sub['verdict']}（原始：{sub.get('raw_verdict') or '-'}）")
    lines.append(f"- 提交时间：{sub.get('submitted_at')}")
    lines.append(f"- 语言：{sub.get('language')}")
    lines.append(f"- 标签：{', '.join(sub.get('tags') or []) or '-'}")
    lines.append(f"- Git commit：`{sub.get('git_commit') or '-'}`")
    lines.append(f"- 报告生成：{datetime.now().astimezone().isoformat(timespec='seconds')}")
    lines.append("")
    lines.append("## 结论摘要")
    lines.append("")
    lines.append(_summary(data))
    lines.append("")
    lines.append("## 尝试链与标签压力")
    lines.append("")
    if cluster.get("chain"):
        lines.append(" → ".join(
            f"#{item['attempt']} {item['verdict']}" for item in cluster["chain"]
        ))
        lines.append("")
        for item in cluster["chain"]:
            mark = " ← 当前" if item.get("is_current") else ""
            lines.append(f"- #{item['attempt']} {item['verdict']} · {item['submitted_at']}{mark}")
    else:
        lines.append("没有同一题目的尝试链。")
    if tag_pressure.get("rows"):
        lines.append("")
        lines.append("| 标签 | 提交数 | AC | 失败率 |")
        lines.append("| --- | ---: | ---: | ---: |")
        for row in tag_pressure["rows"]:
            lines.append(f"| {row['tag']} | {row['total']} | {row['accepted']} | {row['fail_rate']:.0%} |")
    lines.append("")
    lines.append("## 嫌疑区间")
    lines.append("")
    regions = suspects.get("suspect_regions") or []
    if not suspects.get("available"):
        lines.append(f"未做代码级扫描：{suspects.get('reason', '无源码')}")
    elif not regions:
        lines.append("静态规则未命中；这不等于代码没有问题。")
    else:
        lines.append("| 行区间 | 类型 | 置信度 | 提示 |")
        lines.append("| --- | --- | ---: | --- |")
        for region in regions:
            lines.append(
                f"| L{region['start_line']}-{region['end_line']} | {region['kind']} | "
                f"{region.get('confidence', 0):.2f} | {html.escape(str(region.get('hint')))} |"
            )
    stderr = suspects.get("stderr_context") or []
    if stderr:
        lines.append("")
        lines.append("运行时 stderr 末 20 行：")
        lines.append("")
        lines.append("```text")
        lines.extend(str(line) for line in stderr)
        lines.append("```")
    lines.append("")
    lines.append("## 候选补丁")
    lines.append("")
    if patch.get("validated"):
        lines.append(f"来源：{patch.get('provider')} · 模型：{patch.get('model') or '-'} · 格式：{patch.get('format')}")
        lines.append("")
        lines.append("```diff")
        lines.append(str(patch.get("patch") or "").rstrip())
        lines.append("```")
        if patch.get("warnings"):
            lines.append("")
            lines.append("验证提示：" + "；".join(patch["warnings"]))
    else:
        lines.append("还没有通过预验证的补丁。")
    lines.append("")
    lines.append("## 沙箱对照")
    lines.append("")
    if sandbox:
        lines.append(f"- runner：{sandbox.get('runner')}（{sandbox.get('isolation')}）")
        lines.append(f"- 样例：{sandbox.get('before', {}).get('passed_samples')}/{sandbox.get('sample_count')} → {sandbox.get('after', {}).get('passed_samples')}/{sandbox.get('sample_count')}")
        lines.append(f"- verdict：{sandbox.get('verdict_before')} → {sandbox.get('verdict_after')}")
        lines.append(f"- 说明：{sandbox.get('note')}")
    else:
        lines.append("尚未运行沙箱验证。")
    lines.append("")
    lines.append("## 原始代码")
    lines.append("")
    lines.append(f"```{_code_language(sub.get('language', ''))}")
    lines.append(str(sub.get("source_code") or "").rstrip())
    lines.append("```")
    lines.append("")
    lines.append("## 下一步建议")
    lines.append("")
    for step in _next_steps(data):
        lines.append(f"- {step}")
    lines.append("")
    return "\n".join(lines)


def _code_language(language: str) -> str:
    lang = language.lower()
    if "python" in lang:
        return "python"
    if "c++" in lang:
        return "cpp"
    if "javascript" in lang or "node" in lang:
        return "javascript"
    return ""


def build_html(data: dict[str, Any]) -> str:
    sub = data["submission"]
    patch = data.get("patch_result") or {}
    sandbox = data.get("sandbox_result") or {}
    cluster = data.get("verdict_cluster") or {}
    suspects = data.get("suspect_result") or {}
    esc = html.escape
    chain = " → ".join(f"#{i['attempt']} {esc(i['verdict'])}" for i in cluster.get("chain", [])) or "-"
    regions = "".join(
        f"<li>L{r['start_line']}-{r['end_line']} · {esc(str(r['kind']))} · {esc(str(r['hint']))}</li>"
        for r in suspects.get("suspect_regions", [])
    ) or "<li>静态规则未命中</li>"
    patch_html = (
        f"<pre class='diff'>{esc(str(patch.get('patch') or ''))}</pre>"
        if patch.get("validated") else "<p>还没有通过预验证的补丁。</p>"
    )
    sandbox_html = (
        f"<p>{esc(str(sandbox.get('runner')))} · verdict {esc(str(sandbox.get('verdict_before')))} → "
        f"{esc(str(sandbox.get('verdict_after')))} · {esc(str(sandbox.get('note')))}</p>"
        if sandbox else "<p>尚未运行沙箱验证。</p>"
    )
    steps = "".join(f"<li>{esc(step)}</li>" for step in _next_steps(data))
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>CodeTrace 复盘报告 · {esc(sub['platform'])}/{esc(sub['problem_id'])}</title>
<style>
body{{font:14px/1.7 -apple-system,"Segoe UI",sans-serif;color:#26313d;background:#fff;max-width:900px;margin:36px auto;padding:0 24px}}
h1{{font-size:24px;border-bottom:2px solid #2563eb;padding-bottom:10px}} h2{{font-size:17px;margin-top:28px;color:#1e40af}}
.meta{{background:#f4f7fb;border-radius:8px;padding:12px 18px}} code,pre{{font-family:Consolas,"Courier New",monospace;font-size:12px}}
pre{{background:#f7f8fa;border:1px solid #dfe5ec;border-radius:6px;padding:12px;overflow:auto;white-space:pre-wrap}}
pre.diff{{border-left:4px solid #2563eb}} li{{margin:4px 0}}
@media print{{body{{margin:0;max-width:none}} button{{display:none}}}}
</style></head><body>
<h1>CodeTrace 复盘报告 · {esc(sub['platform'])}/{esc(sub['problem_id'])}</h1>
<div class="meta"><strong>{esc(str(sub.get('problem_name') or sub['problem_id']))}</strong><br>
提交 {esc(sub['id'])} · verdict {esc(sub['verdict'])} · {esc(str(sub.get('submitted_at')))}<br>
Git <code>{esc(str(sub.get('git_commit') or '-'))}</code></div>
<h2>结论摘要</h2><p>{esc(_summary(data))}</p>
<h2>尝试链与标签压力</h2><p>{chain}</p>
<h2>嫌疑区间</h2><ul>{regions}</ul>
<h2>候选补丁</h2>{patch_html}
<h2>沙箱对照</h2>{sandbox_html}
<h2>原始代码</h2><pre>{esc(str(sub.get('source_code') or ''))}</pre>
<h2>下一步建议</h2><ul>{steps}</ul>
</body></html>"""
