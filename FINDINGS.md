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

## F2 — Every provider call fails with `InvalidURL: Invalid port: ':1]'` when NO_PROXY contains a bare `::1`

- **Severity:** total breakage of the SDK on affected machines, with an error
  message that blames the provider.
- **Repro (minimal):**
  1. Use a machine whose `NO_PROXY` contains an unbracketed `::1` entry
     (this VM's `NO_PROXY` is
     `localhost,127.0.0.1,::1,[::1],198.19.0.1,...` — a shape produced by
     common container/CI images).
  2. Configure any provider, e.g. `openminion setup --provider ollama
     --model qwen2.5:1.5b --no-chat`.
  3. Run any `Agent.run(...)` (or `examples/sdk/tool_agent.py`).
  4. Result: `ProviderError: PROVIDER_ERROR: The configured model provider
     failed before it could return a decision (InvalidURL: Invalid port:
     ':1]')`. Reproduced identically against the Ollama provider
     (127.0.0.1:11434) and a custom OpenAI-compatible provider
     (127.0.0.1:8080).
- **Root cause (isolated):** `ProviderHTTPClient`
  (`modules/llm/providers/transport/client.py`) builds
  `httpx.Client(follow_redirects=True, trust_env=True)`. With httpx 0.29.0,
  env-proxy parsing of the `NO_PROXY` entry `::1` raises
  `InvalidURL: Invalid port: ':1]'` — plain
  `httpx.Client(trust_env=True).get("http://127.0.0.1:11434/api/version")`
  fails the same way with no OpenMinion code involved, and succeeds the
  moment `NO_PROXY` is sanitised to `localhost,127.0.0.1`.
- **Expected:** loopback provider calls should not be broken by proxy-env
  parsing (loopback is bypassed anyway); failing that, the error should
  name the proxy environment as the cause instead of telling the user to
  "retry or switch models".
- **Impact:** on affected machines the SDK cannot make a single model call
  out of the box — including fully local, no-network providers — and the
  failure looks like a provider outage.
- **Workaround used by ChangeWatch:** sanitise `NO_PROXY`/`no_proxy` to
  `localhost,127.0.0.1` before importing openminion (see `changewatch.py`).
- **Issue:** https://github.com/openminion/openminion/issues/897

## F3 — Default provider `timeout_seconds` is 60, too small for local models

- **Issue:** https://github.com/openminion/openminion/issues/898

- **Observed:** both the `ollama` and `openai` provider entries written by
  `openminion setup` carry `timeout_seconds: 60`. A local 1.5B model on CPU
  generates ~4 tokens/s, so a routine 300-token agent reply needs ~75 s and
  every turn dies against the 60 s provider timeout.
- **Expected:** setup for a local provider (or `doctor`) should warn that
  the default request timeout assumes a hosted provider's latency.
- **Workaround:** raise `timeout_seconds` to 1200 in `agents.json`
  (documented in ChangeWatch's README).
- **Addendum (same build, added as a comment on issue #898):** a third
  layer exists — the brain's plan budget `plan_auto_scale.max_elapsed_ms`
  (default 300_000) stops slow turns with a plain-text
  `Stopped: turn time limit reached (300s/300s)` result and **no
  exception**, so application code sees a "successful" run whose text is
  the stop notice. It is adjustable only via
  `module_configs.brain.plan_auto_scale` in `agents.json` (we set
  3_600_000) or a `brain.yaml`; neither `setup` nor `doctor` mentions it.

## F4 — `setup` for a keyless local endpoint demands a credential env var

- **Issue:** https://github.com/openminion/openminion/issues/899

- **Observed:** `openminion setup --provider custom-openai-compatible
  --base-url http://127.0.0.1:8080/v1 ... --no-chat` fails with
  `Missing credential for Custom OpenAI-compatible endpoint. Export
  OPENAI_COMPATIBLE_API_KEY or confirm local config storage interactively.`
  A llama.cpp server needs no key; in non-interactive mode the only path
  is exporting a dummy key. (The key is correctly NOT stored inline —
  config keeps `api_key_env` — but the non-interactive flow should accept
  an explicit `--no-key`/empty credential for loopback base URLs.)
- **Impact:** friction + a confusing signal that a secret is required for a
  local, unauthenticated endpoint.

## F5 — Cross-process session recall confabulates despite a persisted transcript

- **Repro:** process A: `Agent(session_id="probe-session-persistence")`,
  run "Remember this codename for our project: teal-falcon-42. Reply with
  OK." → replies OK. Process B (new process, same `OPENMINION_HOME`, same
  `session_id`): run "What is the codename for our project?" → answers
  **"Changewatch-minion"** — a value invented from ambient workspace
  context (the working directory name), not the stored fact.
- **Storage evidence (sqlite, `state/openminion.db`):** the session record
  and both turns' messages persisted correctly across the process boundary;
  the fact is present in the transcript. `memory_records` contains **zero**
  rows — nothing was ever promoted into the memory store by either turn.
- **Transcript pollution:** the single inbound "Remember…" message appears
  **5 times** in the session's messages (appended once per internal
  continuation/retry of the turn), while the outbound reply appears once.
- **Expected:** a same-session recall should answer from the persisted
  history ("teal-falcon-42"), and a stored fact should either land in
  `memory_records` or the docs should state plainly that `session_id`
  continuity is transcript-only and recall depends on context assembly.
- **Impact on ChangeWatch:** the design originally relied on session
  recall for its "what changed since last time" feature. After this probe
  it carries the previous run's structured profile explicitly instead
  (see `changewatch/pipeline.py` stage 3) — the session is still used
  within a run, but cross-run memory no longer depends on recall.
- **Issue:** https://github.com/openminion/openminion/issues/896

## F6 — Injected `task_update` schema carries a regex `pattern` that GBNF-converting servers reject: every tool call fails

- **Severity:** total breakage of tool use against llama.cpp-class local
  servers (the documented custom-endpoint route).
- **Issue:** https://github.com/openminion/openminion/issues/900
- **Symptom:** any `Agent` with tools, run against llama.cpp
  (`llama-server --jinja`) via the `custom-openai-compatible` preset,
  fails every decide call:
  `ProviderError: openai request failed with HTTP 400: Failed to parse grammar`.
  Tool-less and structured-output calls succeed.
- **Root cause (bisected against the captured wire request):** the brain
  injects a `task_update` argument into **every** tool's parameter schema
  (`modules/brain/loop/context/task_context.py`). Its nested
  `TaskCondition.key` carries `pattern: "^[\\w.-]+$"`. llama.cpp converts
  tool schemas to a GBNF grammar and its converter cannot translate the
  `\w` class in that pattern.
  - Verbatim captured request → 400.
  - Remove `task_update` → 200. Remove **only** `pattern` (keep `$ref`)
    → 200. Inline the `$defs` but keep `pattern` → 400. Strip
    `maxLength`/`minLength`/`maxItems`/`minimum` but keep `pattern` → 400.
- **Expected:** the injected schema should stay within the JSON-schema
  subset that grammar-converting transports can express (e.g. spell the
  class as `[A-Za-z0-9_.-]`, or keep `pattern` out of the wire schema and
  validate it runtime-side), or the failure should name the offending
  schema instead of a bare "Failed to parse grammar".
- **Impact:** tool use — the SDK's core value — is unavailable on a
  mainstream local-inference server, and the error gives no hint that an
  SDK-injected schema (not the user's tool) is at fault.
- **Workaround used by ChangeWatch:** `scripts/schema_shim.py`, a
  loopback proxy that strips `pattern` keys from tool/response schemas
  in transit (the runtime validates arguments itself; the keyword is a
  model-facing hint) and logs every removal.

<!-- Further findings are appended as the build proceeds. -->
