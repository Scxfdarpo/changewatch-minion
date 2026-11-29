#!/usr/bin/env python3
"""ChangeWatch command line.

Usage:
    python changewatch.py <repo_path> <base>..<head> --out report.md \
        [--approve-writes] [--demo-gate] [--model MODEL]

Exit codes: 0 = report published, 4 = publication denied by the approval
gate (nothing was written), 1 = pipeline failure.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Keep OpenMinion state inside the project unless the operator overrides it,
# so runs are self-contained and reproducible from a clean checkout.
_PROJECT_ROOT = Path(__file__).resolve().parent
os.environ.setdefault("OPENMINION_HOME", str(_PROJECT_ROOT / ".openminion"))
os.environ.setdefault(
    "OPENMINION_DATA_ROOT", str(_PROJECT_ROOT / ".openminion" / "data")
)

from changewatch.pipeline import run_changewatch  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="Path to the Git repository to analyse")
    parser.add_argument("range", help="Change range, e.g. HEAD~3..HEAD")
    parser.add_argument("--out", default="examples/reports/report.md")
    parser.add_argument(
        "--approve-writes",
        action="store_true",
        help="Approve the publisher handoff (default: deny, nothing is written)",
    )
    parser.add_argument(
        "--demo-gate",
        action="store_true",
        help="Demonstrate the gate: first attempt denied, second approved",
    )
    parser.add_argument("--model", default=None, help="Ollama model override")
    args = parser.parse_args()

    try:
        summary = run_changewatch(
            args.repo,
            args.range,
            args.out,
            approve_writes=args.approve_writes,
            demo_gate=args.demo_gate,
            model=args.model,
            openminion_exe=str(Path(sys.executable).parent / "openminion"),
        )
    except Exception as exc:
        print(f"changewatch failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({k: v for k, v in summary.items() if k != "facts"}, indent=1))
    return 0 if summary["published"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
