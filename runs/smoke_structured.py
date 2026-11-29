"""Structured-output probe with the pipeline's retry pattern.

One AgentOutputValidationError -> retry once with a sterner instruction.
"""

import os
import time

os.environ.setdefault("OPENMINION_HOME", os.path.expanduser(
    "~/workspace/dorahacks/cortensor/changewatch-minion/.openminion-llama"))
os.environ.setdefault("OPENMINION_DATA_ROOT", os.environ["OPENMINION_HOME"])
for var in ("NO_PROXY", "no_proxy"):
    if "::1" in os.environ.get(var, ""):
        os.environ[var] = "localhost,127.0.0.1"
os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-no-key")

from openminion import Agent  # noqa: E402
from openminion.api.agent import AgentOutputValidationError  # noqa: E402
from pydantic import BaseModel  # noqa: E402


class Verdict(BaseModel):
    decision: str
    reason: str


def main() -> None:
    with Agent(name="changewatch-minion", output_type=Verdict,
               session_id="probe-structured") as agent:
        for attempt in (1, 2):
            prompt = "Review this statement and return the verdict: 'The demo passed its checks.'"
            if attempt > 1:
                prompt += " Respond with the JSON object only, no prose."
            t0 = time.time()
            try:
                out = agent.run(prompt, timeout_seconds=1200)
                print(f"attempt {attempt}: OK in {time.time()-t0:.0f}s: "
                      f"{out.output.model_dump_json()}", flush=True)
                return
            except AgentOutputValidationError as exc:
                print(f"attempt {attempt}: AgentOutputValidationError after "
                      f"{time.time()-t0:.0f}s: {str(exc)[:160]}", flush=True)
    raise SystemExit(1)


if __name__ == "__main__":
    main()
