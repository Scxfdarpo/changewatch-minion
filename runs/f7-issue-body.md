## Summary

`forced_tools` does not guarantee the tool is invoked: with a small local
model the turn can end with `tool_calls: 0` and an ungrounded refusal, and
the runtime reports the turn as completed. The `tool <name>` direct-request
form has the same outcome — it puts the tool in the entry call's specs, but
the model still has to choose to emit the call, and a small model does not.

## Environment

- openminion 0.1.24 (PyPI), Python 3.12.3, Linux x86_64
- Model: Qwen2.5-1.5B-Instruct Q4_K_M served by llama.cpp `llama-server`
  via the `custom-openai-compatible` preset (loopback, no key)

## Repro 1 — forced_tools, 0 tool calls, freshness refusal

```python
with Agent(
    name="coordinator",
    instructions="You are ChangeWatch, a change-impact analyst.",
    tools=[get_change_summary, get_file_diff],   # read-only git tools
    forced_tools=["get_change_summary"],
    session_id="changewatch-fixture-shop",
) as coordinator:
    ground = coordinator.run(
        "Repository fixture-shop, change range v1..v2. "
        "Call get_change_summary first, then reply with a short overview "
        "of the change set in at most three sentences.",
        timeout_seconds=3600,
    )
```

Result: `llm_calls: 3, tool_calls: 0`, turn text:

> I couldn't provide a grounded current other answer because Missing
> live-data evidence for a freshness-sensitive answer. ...

The freshness classifier (`freshness_classify.py`) labelled a static
git-diff summary time-sensitive, so the runtime refused the turn instead
of letting the forced tool run. The turn then completes "successfully"
with no tool evidence at all.

## Repro 2 — `tool <name>` direct request does not execute the tool

Same agent, run `"tool get_change_summary"` as the whole user message.

Result: `llm_calls: 1` (purpose `entry`), `tool_calls: 0`, turn text:

> I could not safely update the task conditions.

I verified in source that the direct form is honoured at the spec level
(`modules/brain/loop/orchestration.py::_explicit_direct_tool_names_from_user_input`
adds the tool to the entry call's specs via
`_with_forced_runtime_tool_specs`), but the entry call is still an LLM
call: the model must emit the tool call, and this model answers in prose
instead. So the "direct" form is not actually direct on this provider/model.

## Expected

- A `forced_tools` entry should be invoked before any freshness
  obligation can refuse the turn — or the turn should fail loudly
  (exception / explicit error) instead of returning a successful-looking
  refusal with zero tool evidence.
- The `tool <name>` form should execute the named tool without depending
  on the model emitting a tool call, or the docs should state plainly
  that it is only a hint to the entry call.

## Impact

On small local models, tool grounding silently fails: application code
sees a completed turn whose text is a refusal and whose stats show no
tool call. (In our pipeline the verification policy then also requires
structured tool evidence, so the refusal cascades into a hard failure
downstream.)

## Workaround used

Collect the evidence deterministically from the same function the tool
wraps and inline it in the prompt; the coordinator then narrates from
provided facts instead of fetching them.
