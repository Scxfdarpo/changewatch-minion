"""Markdown rendering for ChangeWatch reports.

Rendering is deterministic: the same report model and run header always
produce the same document, byte for byte.
"""

from __future__ import annotations

from .models import ChangeFacts, ChangeWatchReport


def render_report(
    report: ChangeWatchReport,
    facts: ChangeFacts,
    header_lines: list[str],
    review_failures: list[str],
) -> str:
    lines: list[str] = []
    lines.append(f"# ChangeWatch — {report.repo_name} `{report.range}`")
    lines.append("")
    lines.append("## Run header")
    lines.append("")
    for line in header_lines:
        lines.append(f"- {line}")
    lines.append("")
    lines.append(f"**Headline:** {report.headline}")
    lines.append("")
    lines.append(f"**Overall risk:** {report.overall_risk}")
    lines.append("")
    if report.delta_since_last_run:
        lines.append("## What changed since last time")
        lines.append("")
        lines.append(report.delta_since_last_run)
        lines.append("")
    lines.append("## Change set")
    lines.append("")
    lines.append(
        f"{len(facts.commits)} commit(s), {len(facts.files)} file(s), "
        f"+{facts.total_additions} / -{facts.total_deletions} lines."
    )
    lines.append("")
    for c in facts.commits:
        lines.append(f"- `{c.sha}` {c.subject} ({c.author})")
    lines.append("")
    lines.append("## Cluster reviews")
    for review in report.cluster_reviews:
        lines.append("")
        lines.append(f"### {review.cluster} — risk: {review.risk_level}")
        lines.append("")
        lines.append(review.summary)
        if review.behavior_changes:
            lines.append("")
            lines.append("Behavior changes:")
            for item in review.behavior_changes:
                lines.append(f"- {item}")
        if review.tests_touched:
            lines.append("")
            lines.append(f"Tests touched: {', '.join(review.tests_touched)}")
        if review.tests_missing:
            lines.append("")
            lines.append("Tests possibly missing:")
            for item in review.tests_missing:
                lines.append(f"- {item}")
        if review.notable_files:
            lines.append("")
            lines.append(f"Notable files: {', '.join(review.notable_files)}")
    if review_failures:
        lines.append("")
        lines.append("## Review failures (reported, never dropped silently)")
        lines.append("")
        for failure in review_failures:
            lines.append(f"- {failure}")
    if report.recommendations:
        lines.append("")
        lines.append("## Recommendations")
        lines.append("")
        for rec in report.recommendations:
            lines.append(f"- {rec}")
    lines.append("")
    return "\n".join(lines)
