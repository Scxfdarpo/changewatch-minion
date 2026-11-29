# Findings — OpenMinion 0.1.24 (from building ChangeWatch)

Every finding below was observed on the stated version/environment, with a
minimal repro, expected vs actual behaviour, and impact. Findings are filed
as GitHub issues on openminion/openminion first (per the Hackathon #5 bonus
rules); issue links are added next to each entry as they are filed. Fix PRs
follow only after a maintainer confirms the fix is in scope.

Environment: openminion 0.1.24 (PyPI), Python 3.12.3, Linux x86_64,
Ollama 0.13.1, model qwen2.5:3b (local, CPU).

## F1 — `ollama pull` CLI stalls silently against a proxy; API pull works

- **Status:** environment-specific; recorded for reproducibility, may not be
  an SDK defect (Ollama is upstream of OpenMinion). Kept here because the
  SDK's documented local-model path (`ollama pull` then `openminion setup
  --provider ollama`) is what a new user follows.
- **Observed:** `ollama pull qwen2.5:3b` connected to the server and sat for
  ~5 minutes with zero bytes downloaded and no output; the same pull issued
  against the HTTP API (`POST /api/pull`) downloaded immediately in parallel
  chunks.
- **Impact:** a first-time user following the provider README concludes the
  local-model path is broken.

<!-- Further findings are appended as the build proceeds. -->
