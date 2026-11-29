# M4.8.4 Task 1 — non-retryable invalid arguments

Implemented first, before the structured action strategy.

A request-local list records tool names that fail `invalid_arguments`. Invalid arguments never
execute. The first failure includes `retryable:false`, schema locations/rule names and a safe
instruction to clarify/respond. The next model invocation excludes blocked tool definitions.
If a backend nevertheless requests a blocked name, the runtime emits `tool_retry_blocked`, executes
nothing for that call, and terminates that run instead of making another repair-model invocation.
This also protects repeated calls in the same batch. Existing execution limits remain in force.

A successful call does not block its tool; repeated successful calls remain valid. Every new
`run`/`stream` has a fresh restriction list, including concurrent sessions. No argument coercion,
provider retry, registry mutation or new runtime loop was introduced. Other error classes preserve
existing behavior. Validation descriptions omit raw input values and implementation exceptions.

Focused verification executed:

```text
.venv/bin/pytest -q tests/test_nonretryable_tools.py tests/test_runtime.py
26 passed in 0.65s
```

Tests cover run/stream clarification, schema removal, privacy of error payloads, next-request reset,
same-batch restriction, stubborn repair termination, and existing repeated successful tool calls.
Full regression results will be collected in the final M4.8.4 report.
