"""The gated write side of ChangeWatch.

Only the publisher agent holds this tool. The output path is staged by
the application (the operator chose it on the command line), and the
report content is staged by the pipeline after the model stages composed
it — the content never passes through model tokens on its way to disk,
so the publisher cannot silently corrupt it by re-typing it (the 1.5B
local model failed the copy-through-handoff 1 time in 2; see FINDINGS.md
F9). The permission boundary is unchanged: the tool is WRITE-scope,
only the publisher agent holds it, and it can only run after the
approval-gated handoff.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from openminion import tool

_STAGED: dict[str, str] = {}


def stage_output_path(path: str) -> None:
    _STAGED["path"] = path


def stage_report_content(markdown: str) -> None:
    _STAGED["content"] = markdown


@tool(min_scope="WRITE", idempotent=False)
def write_report() -> str:
    """Write the staged ChangeWatch report to the staged output path."""
    path = _STAGED.get("path")
    if not path:
        return "error: no output path staged"
    content = _STAGED.get("content")
    if content is None:
        return "error: no report content staged"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return f"wrote {len(content)} chars to {target} sha256={digest}"
