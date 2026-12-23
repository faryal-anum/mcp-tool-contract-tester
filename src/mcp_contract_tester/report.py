"""Console and HTML reporting for MCP contract check results.

The HTML report is a single self-contained file: inline CSS and inline
SVG only, no external assets, so it can be attached to a CI run or shared
as-is.
"""

from __future__ import annotations

import html
import math
from typing import Any, Iterable

from .core import CheckReport, DiffReport, Finding

__all__ = ["render_console", "render_diff_console", "render_html"]

_SEVERITY_LABEL = {"error": "ERROR", "warning": "WARN", "info": "INFO"}
_SEVERITY_COLOR = {"error": "#f87171", "warning": "#fbbf24", "info": "#38bdf8"}


def render_console(report: CheckReport, title: str = "MCP tool contract check") -> str:
    """Render a compact console summary table for a check report."""
    counts = report.counts
    gate = "PASS" if report.passed else "FAIL"
    lines = [
        title,
        "=" * len(title),
        f"Tools checked : {report.tool_count}",
        f"Score         : {report.score}/100  (grade {report.grade})",
        f"Release gate  : {gate}  (minimum score {report.min_score}, no errors allowed)",
        f"Findings      : {counts['error']} error(s), "
        f"{counts['warning']} warning(s), {counts['info']} info",
        "",
    ]
    if not report.findings:
        lines.append("No findings. Every tool contract is clean.")
        return "\n".join(lines)

    header = f"{'SEVERITY':<9} {'CODE':<34} {'TOOL':<24} MESSAGE"
    lines.append(header)
    lines.append("-" * len(header))
    for finding in report.findings:
        lines.append(
            f"{_SEVERITY_LABEL.get(finding.severity, finding.severity):<9} "
            f"{finding.code:<34} {finding.tool[:24]:<24} {finding.message}"
        )
        lines.append(f"{'':<9} {'fix: ' + finding.fix}")
    return "\n".join(lines)


def render_diff_console(diff: DiffReport, title: str = "MCP contract diff") -> str:
    """Render a console summary of a contract diff."""
    lines = [
        title,
        "=" * len(title),
        f"Recommended version bump : {diff.semver}",
        f"Breaking changes         : {len(diff.breaking)}",
        f"Non-breaking changes     : {len(diff.non_breaking)}",
        "",
    ]
    if not diff.changes:
        lines.append("No changes. The two contracts are identical.")
        return "\n".join(lines)
    for change in diff.changes:
        marker = "BREAKING" if change.breaking else "ok      "
        lines.append(f"[{marker}] {change.kind:<24} {change.tool:<24} {change.detail}")
    return "\n".join(lines)


def _score_ring(score: int) -> str:
    radius = 62
    circumference = 2 * math.pi * radius
    filled = circumference * max(0, min(100, score)) / 100
    color = "#34d399" if score >= 80 else "#fbbf24" if score >= 60 else "#f87171"
    return (
        '<svg width="168" height="168" viewBox="0 0 168 168" role="img" '
        f'aria-label="Score {score} of 100">'
        '<circle cx="84" cy="84" r="62" fill="none" stroke="#1e293b" stroke-width="14"/>'
        f'<circle cx="84" cy="84" r="62" fill="none" stroke="{color}" stroke-width="14" '
        f'stroke-linecap="round" stroke-dasharray="{filled:.1f} {circumference:.1f}" '
        'transform="rotate(-90 84 84)"/>'
        f'<text x="84" y="82" text-anchor="middle" font-size="40" font-weight="700" '
        f'fill="#f8fafc">{score}</text>'
        '<text x="84" y="106" text-anchor="middle" font-size="13" fill="#94a3b8">'
        "of 100</text></svg>"
    )


def _severity_bars(report: CheckReport) -> str:
    counts = report.counts
    peak = max(1, max(counts.values()))
    rows = []
    for severity in ("error", "warning", "info"):
        count = counts[severity]
        width = round(100 * count / peak)
        rows.append(
            '<div class="bar-row">'
            f'<span class="bar-label">{severity}s</span>'
            '<span class="bar-track">'
            f'<span class="bar-fill" style="width:{width}%;'
            f'background:{_SEVERITY_COLOR[severity]}"></span></span>'
            f'<span class="bar-count">{count}</span></div>'
        )
    return "\n".join(rows)


def _findings_table(findings: Iterable[Finding]) -> str:
    findings = list(findings)
    if not findings:
        return '<p class="clean">No findings. Every tool contract is clean.</p>'
    rows = []
    for finding in findings:
        color = _SEVERITY_COLOR.get(finding.severity, "#94a3b8")
        rows.append(
            "<tr>"
            f'<td><span class="pill" style="color:{color};border-color:{color}">'
            f"{html.escape(finding.severity)}</span></td>"
            f"<td><code>{html.escape(finding.code)}</code></td>"
            f"<td>{html.escape(finding.tool)}</td>"
            f"<td>{html.escape(finding.message)}"
            f'<div class="fix">Fix: {html.escape(finding.fix)}</div></td>'
            "</tr>"
        )
    return (
        "<table><thead><tr><th>Severity</th><th>Code</th><th>Tool</th>"
        "<th>Finding</th></tr></thead><tbody>"
        + "\n".join(rows)
        + "</tbody></table>"
    )


def _tool_cards(tools: list[dict[str, Any]], report: CheckReport) -> str:
    if not tools:
        return ""
    per_tool: dict[str, int] = {}
    for finding in report.findings:
        per_tool[finding.tool] = per_tool.get(finding.tool, 0) + 1
    cards = []
    for tool in tools:
        name = str(tool.get("name", "<unnamed>"))
        description = str(tool.get("description", ""))
        schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
        params = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        issues = per_tool.get(name, 0)
        status = "clean" if issues == 0 else f"{issues} finding(s)"
        status_color = "#34d399" if issues == 0 else "#fbbf24"
        cards.append(
            '<div class="card">'
            f'<div class="card-name"><code>{html.escape(name)}</code>'
            f'<span style="color:{status_color}">{html.escape(status)}</span></div>'
            f'<p>{html.escape(description[:180])}</p>'
            f'<div class="card-meta">{len(params)} parameter(s)</div>'
            "</div>"
        )
    return '<section><h2>Tools</h2><div class="cards">' + "\n".join(cards) + "</div></section>"


def _diff_section(diff: DiffReport | None) -> str:
    if diff is None:
        return ""
    rows = []
    for change in diff.changes:
        label = "breaking" if change.breaking else "non-breaking"
        color = "#f87171" if change.breaking else "#34d399"
        rows.append(
            "<tr>"
            f'<td><span class="pill" style="color:{color};border-color:{color}">'
            f"{label}</span></td>"
            f"<td><code>{html.escape(change.kind)}</code></td>"
            f"<td>{html.escape(change.tool)}</td>"
            f"<td>{html.escape(change.detail)}</td></tr>"
        )
    body = (
        "<table><thead><tr><th>Impact</th><th>Change</th><th>Tool</th>"
        "<th>Detail</th></tr></thead><tbody>" + "\n".join(rows) + "</tbody></table>"
        if rows
        else '<p class="clean">No changes between the two contracts.</p>'
    )
    return (
        "<section><h2>Contract diff</h2>"
        f'<p>Recommended version bump: <strong>{html.escape(diff.semver)}</strong> '
        f"({len(diff.breaking)} breaking, {len(diff.non_breaking)} non-breaking)</p>"
        f"{body}</section>"
    )


_CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; padding: 40px 24px 64px; background: #070b14; color: #e2e8f0;
  font-family: "Segoe UI", system-ui, -apple-system, sans-serif; }
main { max-width: 1080px; margin: 0 auto; }
header p { color: #94a3b8; margin: 4px 0 0; }
h1 { margin: 0; font-size: 30px; letter-spacing: -0.02em; }
h2 { margin: 36px 0 14px; font-size: 19px; }
.hero { display: flex; gap: 36px; flex-wrap: wrap; align-items: center;
  background: linear-gradient(135deg, #0f172a, #111c33); border: 1px solid #1e293b;
  border-radius: 18px; padding: 28px 32px; margin-top: 24px; }
.hero-stats { flex: 1; min-width: 280px; }
.gate { font-size: 15px; margin-bottom: 18px; }
.gate strong { padding: 3px 12px; border-radius: 999px; border: 1px solid; }
.bar-row { display: flex; align-items: center; gap: 12px; margin: 8px 0; }
.bar-label { width: 84px; color: #94a3b8; font-size: 13px; text-transform: capitalize; }
.bar-track { flex: 1; height: 10px; background: #1e293b; border-radius: 999px;
  overflow: hidden; }
.bar-fill { display: block; height: 100%; border-radius: 999px; }
.bar-count { width: 32px; text-align: right; font-variant-numeric: tabular-nums; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 14px; }
.card { background: #0f172a; border: 1px solid #1e293b; border-radius: 14px;
  padding: 16px 18px; }
.card-name { display: flex; justify-content: space-between; gap: 10px;
  font-size: 14px; }
.card p { color: #94a3b8; font-size: 13px; line-height: 1.55; min-height: 40px; }
.card-meta { color: #64748b; font-size: 12px; }
table { width: 100%; border-collapse: collapse; background: #0f172a;
  border: 1px solid #1e293b; border-radius: 14px; overflow: hidden;
  font-size: 13.5px; }
th, td { text-align: left; padding: 11px 14px; border-bottom: 1px solid #1e293b;
  vertical-align: top; }
th { color: #94a3b8; font-weight: 600; background: #0b1220; }
code { color: #7dd3fc; font-family: Consolas, "SF Mono", monospace; font-size: 12.5px; }
.pill { border: 1px solid; border-radius: 999px; padding: 1px 9px; font-size: 11.5px;
  white-space: nowrap; }
.fix { color: #94a3b8; margin-top: 4px; }
.clean { color: #34d399; }
footer { margin-top: 44px; color: #64748b; font-size: 12.5px; }
"""


def render_html(
    report: CheckReport,
    tools: list[dict[str, Any]] | None = None,
    diff: DiffReport | None = None,
    title: str = "MCP Tool Contract Report",
) -> str:
    """Render a self-contained dark dashboard HTML report."""
    gate_label = "PASS" if report.passed else "FAIL"
    gate_color = "#34d399" if report.passed else "#f87171"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<header>
<h1>{html.escape(title)}</h1>
<p>Model Context Protocol tool contract testing &middot; schema lint, safety
guardrails and breaking-change detection for AI agents.</p>
</header>
<section class="hero">
{_score_ring(report.score)}
<div class="hero-stats">
<div class="gate">Release gate
<strong style="color:{gate_color};border-color:{gate_color}">{gate_label}</strong>
&nbsp; grade <strong>{html.escape(report.grade)}</strong> &middot;
{report.tool_count} tool(s) checked &middot; minimum score {report.min_score}</div>
{_severity_bars(report)}
</div>
</section>
{_tool_cards(tools or [], report)}
<section><h2>Findings</h2>{_findings_table(report.findings)}</section>
{_diff_section(diff)}
<footer>Generated by mcp-tool-contract-tester &middot; Faryal Anum, Software
Engineer and Graphic Designer</footer>
</main>
</body>
</html>
"""
