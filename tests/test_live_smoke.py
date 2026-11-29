"""Live-model smoke test.

Skipped unless CHANGEWATCH_LIVE=1 and an Ollama server answers on
127.0.0.1:11434. This is the one test that proves the pipeline talks to a
real model; everything else in the suite is deterministic.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("CHANGEWATCH_LIVE") != "1",
    reason="set CHANGEWATCH_LIVE=1 to run the live-model smoke test",
)


def _ollama_up() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def test_full_pipeline_on_fixture(fixture_repo: Path, tmp_path: Path) -> None:
    if not _ollama_up():
        pytest.skip("ollama server not reachable")
    from changewatch.pipeline import run_changewatch

    out = tmp_path / "report.md"
    summary = run_changewatch(
        str(fixture_repo),
        "v1..v2",
        str(out),
        approve_writes=True,
        log_path=str(tmp_path / "run.log"),
    )
    assert summary["published"] is True
    text = out.read_text(encoding="utf-8")
    assert "ChangeWatch" in text
    assert "pricing" in text.lower()
    json.dumps(summary["report"])  # report model stays JSON-serialisable
