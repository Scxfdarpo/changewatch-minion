"""The gated write side of ChangeWatch.

Only the publisher agent holds this tool. The output path is staged by the
application (the operator chose it on the command line); the tool's content
argument is the report text the publisher received through the handoff, so
what lands on disk is exactly what the publisher decided to publish.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from openminion import tool

_STAGED: dict[str, str] = {}


def stage_output_path(path: str) -> None:
    _STAGED["path"] = path


@tool(min_scope="WRITE", idempotent=False)
def write_report(content: str) -> str:
    """Write the completed ChangeWatch report to the staged output path."""
    path = _STAGED.get("path")
    if not path:
        return "error: no output path staged"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return f"wrote {len(content)} chars to {target} sha256={digest}"
