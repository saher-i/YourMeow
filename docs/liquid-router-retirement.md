# Liquid-era router retirement

Removed the old boolean-output prompt (`ROUTER_PROMPT`) and its inference branch. Active routing
now always uses the named-route schema; the internal normalized boolean decision is unchanged.
RouterConfig and Studio command validation reject the retired `boolean` format. Historical traces
still accept it for read-only inspection. Studio no longer offers a format selector.

NegoCat keeps Arch-Router as its default and applies the same named-route contract to custom router
IDs, without model-name guessing. The generic backend remains model-agnostic. This does not blacklist
Liquid as an arbitrary user-provided LLM, remove its independent PlanCat option, unload any model,
or delete old session/preference/benchmark data.

The previous `NegoCat/examples/verify_reasoning_router.py` was removed from active examples and
preserved verbatim as [historical source](examples/reasoning-router/legacy/verify_reasoning_router.py.txt).
Arch's existing prompts, route descriptions, executor loop, thinking overrides and failure policy
were not changed. No new live benchmark was run for this removal.

Executed verification:

- YourMeow Python 3.13 and 3.11: **292 passed, 1 skipped** each.
- Minimal base environment: **38 passed, 38 skipped**.
- NegoCat two local environments: **22 passed** each.
- Frontend: **53 passed**; offline browser: **12 passed**.
- Ruff, formatting, Prettier, frontend/Python builds and dependency checks passed.
- Updated local wheels installed in both NegoCat environments; installed source verified.

Restart an already running Studio to apply the new package. No commit, push, tag or publication
was performed. See [current launch/API guide](arch-router.md).
