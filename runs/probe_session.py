#!/usr/bin/env python3
"""Probe: does an OpenMinion named session persist across processes?

Usage:
    python probe_session.py remember   # process A: store a fact
    python probe_session.py recall     # process B: ask for the fact back

Both processes use the same OPENMINION_HOME (set by changewatch.py's
defaults via the environment this script sets itself) and the same
session_id. If recall returns the codename, sessions are durable across
processes and ChangeWatch's cross-run memory design holds as built.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("OPENMINION_HOME", str(_ROOT / ".openminion-llama"))
os.environ.setdefault("OPENMINION_DATA_ROOT", str(_ROOT / ".openminion-llama" / "data"))

from openminion import Agent  # noqa: E402

SESSION = "probe-session-persistence"
CODENAME = "teal-falcon-42"


def main() -> int:
    mode = sys.argv[1]
    with Agent(
        name="probe",
        instructions="Answer in one short sentence.",
        tools=[],
        session_id=SESSION,
    ) as agent:
        if mode == "remember":
            result = agent.run(
                f"Remember this codename for our project: {CODENAME}. "
                "Reply with OK.",
                timeout_seconds=1200,
            )
        else:
            result = agent.run(
                "What is the codename for our project?",
                timeout_seconds=1200,
            )
    print(f"{mode}: session={result.session_id} text={result.text.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
