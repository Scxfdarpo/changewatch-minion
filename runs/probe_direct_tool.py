"""Probe: does the SDK's `tool <name>` direct-request form execute the tool
without the freshness classifier refusing (run1-cli.out: llm_calls 3,
tool_calls 0, freshness refusal)?

Usage (from changewatch-minion/):
    OPENMINION_HOME=$PWD/.openminion-llama \
      ~/workspace/dorahacks/cortensor/.venv/bin/python runs/probe_direct_tool.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("OPENMINION_HOME", str(ROOT / ".openminion-llama"))
# F4: setup demands a credential even for the keyless loopback endpoint.
os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-no-key")
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"
sys.path.insert(0, str(ROOT))

from changewatch.gittools import (  # noqa: E402
    get_change_summary,
    get_file_diff,
    set_tool_context,
)
from openminion import Agent  # noqa: E402

set_tool_context(str(ROOT / "examples" / "fixture-shop"), "v1..v2")
with Agent(
    name="coordinator",
    instructions="You are ChangeWatch, a change-impact analyst.",
    tools=[get_change_summary, get_file_diff],
    forced_tools=["get_change_summary"],
    session_id="changewatch-probe-direct-tool",
) as agent:
    result = agent.run("tool get_change_summary", timeout_seconds=600)
    print("TEXT:", (result.text or "")[:800])
    print("STATS:", result.stats)
    print("METADATA:", result.metadata)
