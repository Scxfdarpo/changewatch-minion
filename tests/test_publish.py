"""Deterministic tests for changewatch.publish (gated write side)."""

from __future__ import annotations

from changewatch import publish
from changewatch.publish import (
    stage_output_path,
    stage_report_content,
    write_report,
)


def _reset():
    publish._STAGED.clear()


def test_write_report_writes_staged_content(tmp_path):
    _reset()
    target = tmp_path / "report.md"
    stage_output_path(str(target))
    stage_report_content("# ChangeWatch\n")
    result = write_report()
    assert target.read_text(encoding="utf-8") == "# ChangeWatch\n"
    assert "wrote 13 chars" in result
    assert "sha256=" in result


def test_write_report_missing_path(tmp_path):
    _reset()
    stage_report_content("x")
    assert write_report().startswith("error: no output path staged")


def test_write_report_missing_content(tmp_path):
    _reset()
    stage_output_path(str(tmp_path / "report.md"))
    assert write_report().startswith("error: no report content staged")
