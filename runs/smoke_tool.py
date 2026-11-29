#!/usr/bin/env python3
"""Smoke: one forced tool call + one structured-output call, timed."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("OPENMINION_HOME", str(_ROOT / ".openminion-llama"))
os.environ.setdefault(
    "OPENMINION_DATA_ROOT", str(_ROOT / ".openminion-llama" / "data")
)
os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-no-key")
for _var in ("NO_PROXY", "no_proxy"):
    if "::1" in os.environ.get(_var, ""):
        os.environ[_var] = "localhost,127.0.0.1"

from pydantic import BaseModel  # noqa: E402

from openminion import Agent, tool  # noqa: E402


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""
    return f"order {order_id}: ready"


class Verdict(BaseModel):
    decision: str
    reason: str


def main() -> int:
    t0 = time.time()
    with Agent(
        name="smoke",
        instructions="Use lookup_order and answer in one sentence.",
        tools=[lookup_order],
        forced_tools=["lookup_order"],
        session_id="smoke-tool",
    ) as agent:
        result = agent.run("Check order A-104", timeout_seconds=1200)
    print(f"TOOL OK in {time.time() - t0:.0f}s: {result.text.strip()[:200]}")

    t0 = time.time()
    with Agent(
        name="smoke",
        instructions="Return JSON with string fields named decision and reason.",
        tools=[],
        output_type=Verdict,
        session_id="smoke-structured",
    ) as agent:
        result = agent.run(
            "Approve a demo with passing tests.", timeout_seconds=1200
        )
    print(
        f"STRUCTURED OK in {time.time() - t0:.0f}s: "
        f"{result.output.model_dump_json()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
