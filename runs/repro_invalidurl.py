#!/usr/bin/env python3
"""Minimal repro: capture the URL and proxy mounts when the provider fails."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("OPENMINION_HOME", str(_ROOT / ".openminion-llama"))
os.environ.setdefault(
    "OPENMINION_DATA_ROOT", str(_ROOT / ".openminion-llama" / "data")
)
os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-no-key")

import httpx  # noqa: E402

_orig_build = httpx.Client.build_request
_orig_init = httpx.Client.__init__


def _patched_build(self, method, url, **kwargs):  # type: ignore[no-untyped-def]
    print(f"BUILD_REQUEST {method} {url}", flush=True)
    return _orig_build(self, method, url, **kwargs)


def _patched_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
    _orig_init(self, *args, **kwargs)
    mounts = getattr(self, "_mounts", {})
    print(f"HTTPX MOUNTS: {list(mounts.keys())}", flush=True)


httpx.Client.build_request = _patched_build  # type: ignore[method-assign]
httpx.Client.__init__ = _patched_init  # type: ignore[method-assign]

from openminion import Agent  # noqa: E402


def main() -> int:
    with Agent(name="repro", instructions="Reply with OK.") as agent:
        try:
            result = agent.run("Say OK.")
            print("RESULT:", result.text)
            return 0
        except Exception as exc:
            print(f"FAILED: {type(exc).__name__}: {exc}")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
