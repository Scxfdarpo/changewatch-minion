# ChangeWatch — a Git change-impact analyst on OpenMinion

ChangeWatch reviews a Git change range and produces an evidence-linked
change-impact report. Deterministic read-only tools collect the diff, a
coordinator agent delegates per-cluster review to bounded subagents, each
returns a Pydantic-validated risk review, and a separate publisher agent —
reachable only through an approval-gated handoff — is the only component
allowed to write the report file.

Built on the **OpenMinion 0.1 Python SDK** (openminion 0.1.24) for the
Cortensor Hackathon #5. Everything runs against a **real local model** —
no hosted API key is required.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Serve a local model (either route)
#    Route A (any normal-memory host): Ollama
ollama pull qwen2.5:1.5b
openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
#    Route B (tight-memory hosts): llama.cpp server + custom endpoint —
#    see "Model routes" below; this is the route the recorded runs used.

# 2. Analyse a change range (publication is denied unless approved)
python changewatch.py /path/to/repo v1..v2 --out report.md            # gate denies: nothing written, exit 4
python changewatch.py /path/to/repo v1..v2 --out report.md --approve-writes
python changewatch.py /path/to/repo v1..v2 --out report.md --demo-gate  # deny once, then approve
```

OpenMinion state is kept inside the project (`.openminion/`) unless
`OPENMINION_HOME` / `OPENMINION_DATA_ROOT` are set in the environment.

## How it works

| Stage | What happens | OpenMinion blocks |
| --- | --- | --- |
| Collect | `git log` / `git diff` facts and per-file stats are gathered by plain Python; files are clustered deterministically by directory | Tools (deterministic layer) |
| Ground | A coordinator `Agent` with `get_change_summary` / `get_file_diff` tools (`min_scope="READ_ONLY"`, `idempotent=True`) and `forced_tools=["get_change_summary"]` summarises the change set in a named per-repo session | Agent execution, Tools, Permissions, Sessions |
| Delegate | One bounded `subagent()` per file cluster returns a `FileClusterReview` via `output_type=`; validation failures raise `AgentOutputValidationError`, are retried once, then reported — never silently dropped | Delegation, Structured output, Error handling |
| Compose | A coordinator with `output_type=ReportIntro` writes the headline, overall risk, recommendations — and the delta against the previous run's profile | Structured output, Memory (see below) |
| Publish | A `Handoff` moves the finished report to a separate publisher `Agent`; an `approval_callback` allows or denies the transfer. Only the publisher holds the `write_report` tool (`min_scope="WRITE"`) | Delegation (Handoff), Permissions |

Every report carries a run header: `openminion doctor` summary,
provider/model, session id, per-stage timings, and every typed SDK error
encountered (`ProviderError`, `TurnTimeoutError`,
`AgentOutputValidationError`).

### Cross-run memory — measured, then designed around

The original design relied on the named session to remember the previous
report. We probed that assumption directly (two processes, one
`session_id`, remember/recall): the session and its transcript **do**
persist in storage, but the recall answer was confabulated from ambient
workspace context, and the SDK's `memory_records` stayed empty
(FINDINGS.md F5, upstream issue #896). ChangeWatch therefore carries the
previous run's structured profile explicitly — `runs/profiles/<repo>.json`
is written after each analysis and handed to the composer as data on the
next run. The second report for a repository leads with what changed
since the first. Sessions are still used within a run (ground + compose
share one named session per repo).

## Model routes

ChangeWatch is provider-neutral; the recorded evidence runs used
**Route B** because this build VM shares its RAM with other tenants and
Ollama's load pre-check refused both models we pulled (see BUILDLOG.md).

- **Route A — Ollama (documented default):** `ollama pull qwen2.5:1.5b`
  (or `qwen2.5:3b` with more RAM), then
  `openminion setup --provider ollama --model qwen2.5:1.5b --no-chat`.
- **Route B — llama.cpp (recorded runs):** serve
  `qwen2.5-1.5b-instruct-q4_k_m.gguf` with
  `llama-server --jinja -c 8192 --alias qwen2.5-1.5b-instruct`
  (port 8080), then
  `openminion setup --provider custom-openai-compatible --base-url http://127.0.0.1:8080/v1 --model qwen2.5-1.5b-instruct --no-chat`
  with any dummy `OPENAI_COMPATIBLE_API_KEY` (FINDINGS.md F4).
- **Required config tweak for slow local models:** raise the provider's
  `timeout_seconds` from the default 60 to 1200 in `agents.json`
  (FINDINGS.md F3), and note the `NO_PROXY` workaround in
  `changewatch.py` (FINDINGS.md F2) if your environment sets one.

## Building Blocks Tested

- **Agent execution** — coordinator + publisher agents, multi-turn runs, `Agent` as a context manager
- **Models** — provider-neutral config; local Ollama preset and a custom OpenAI-compatible endpoint (llama.cpp) exercised with the same code
- **Tools** — `@tool(min_scope="READ_ONLY", idempotent=True)` git tools; a `min_scope="WRITE"` report tool; `forced_tools` for the grounding call
- **Permissions** — `approval_callback` allow/deny paths on the publisher handoff; scope separation (analyst is read-only, only the publisher can write)
- **Sessions** — named per-repo `session_id` shared across agent instances within a run; cross-process persistence probed (F5)
- **Memory** — cross-run repo profile carried explicitly after the session-recall probe (F5); delta section in second-run reports
- **Delegation** — `subagent()` per file cluster with per-subagent timeouts; `Handoff` to the publisher agent
- **Structured output** — Pydantic models at every model stage (`FileClusterReview`, `ReportIntro`); `AgentOutputValidationError` path exercised and retried
- **Error handling** — typed errors (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`) caught per stage and recorded in the run header
- **Diagnostics** — `openminion doctor` output in every report header; per-stage timings and token stats logged

## What We Learned

See [FINDINGS.md](FINDINGS.md) for the full reports with repros. Filed as
issues on openminion/openminion (fix PRs follow the event's
issue-first-then-confirm rule):

- **F2 (#897)** — every provider call fails with
  `InvalidURL: Invalid port: ':1]'` when `NO_PROXY` contains a bare `::1`:
  the provider transport's hardcoded `trust_env=True` meets httpx's
  `NO_PROXY` parsing. Root-caused to a minimal httpx-only repro;
  ChangeWatch ships the sanitising workaround.
- **F5 (#896)** — cross-process session recall confabulates despite the
  transcript persisting; `memory_records` is never written; one inbound
  message is appended five times during a single turn.
- **F3 (#898)** — the default provider `timeout_seconds` (60) assumes
  hosted latency and silently kills slow local-model turns.
- **F4 (#899)** — non-interactive `setup` demands a credential env var
  even for keyless loopback endpoints.
- **F1** — `ollama pull` CLI stalled silently behind this VM's proxy
  while the equivalent HTTP API pull worked (upstream of OpenMinion;
  recorded for reproducibility).

## Tests

```bash
python -m pytest tests/ -q          # deterministic suite
CHANGEWATCH_LIVE=1 python -m pytest tests/test_live_smoke.py -q   # needs a live model server
```

## Demo fixtures and sample reports

`python examples/make_fixture.py` builds `examples/fixture-shop`, a tiny
repo with three tags: `v1..v2` changes pricing behaviour with no test
change; `v2..v3` fixes it and adds the missing test. The sample reports in
`examples/reports/` are real ChangeWatch runs over those ranges (plus a
self-referential run over this repository's own history); the matching
run logs are in `runs/`.

## License

MIT — see [LICENSE](LICENSE).
