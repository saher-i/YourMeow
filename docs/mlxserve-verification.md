# MLX Serve — Qwen thinking plus constrained-action smoke test

## Conclusion

**The thinking-to-final-output transition works, but the installed engine does not enforce YourMeow's complete action schema. Do not migrate the agent on the strength of this test.** Two model-only requests were executed, one ON and one OFF, sequentially without retries. No tools executed, no new models downloaded, no YourMeow configuration changed and no LM Studio files patched. Existing LM Studio Qwen weights were reused.

## Environment and method

- MLX Serve26.11.4 fast; MLX0.32.5; AppleM5,16GiB unified memory.
- Server already running on11234. Qwen loaded on demand from `/Users/kitty333/.lmstudio/models/lmstudio-community/Qwen3.5-9B-MLX-4bit` via discovered ID `lmstudio-community/Qwen3.5-9B-MLX-4bit`.
- Exact retained messages and response_schema from run5814736f-0cbe-4be4-85e0-5b97414c98c4, temperature0,max_tokens4096,streaming,include_usage; enable_thinking true versus false. Original LM Studio-specific reasoning_effort removed. No native tools supplied.
- Per-request overall limit180s,read limit60s. ON was the first/cold model load; OFF was subsequently warm. Two samples cannot establish comparative engine performance or routing quality.
- MLX Serve adds its own structured-output instructions/template. Provider input tokens were2022/2024 versus1188/1190 in prior LM Studio probes: identical client messages/schema do not imply identical tokenized engine inputs.
- Actual runtime context17408; no context/engine/settings overrides applied. Defaults include PLD, but schema requests are documented to gate speculative decoding. Server logs and props retained; no optimization campaign performed.

## Actual results

| Mode | Valid against exact schema | First reasoning | First final text | Total latency | Input/output/reasoning tokens | Finish |
|---|---|---:|---:|---:|---|---|
| ON | No |5.620s|45.011s|54.878s|2022 /1198 /1038|stop|
| OFF | Yes |Unavailable|2.747s|20.096s|2024 /346 /reasoning field absent|stop|

For ON, server logs explicitly record both `deferring JSON schema until the reasoning boundary` and `reasoning boundary reached; enforcing final-answer schema`. Final content contained a JSON action document; reasoning content was separate (4367 characters counted but not retained). This confirms the intended phase transition in the actual server rather than a claim inferred solely from successful JSON parsing.

ON requested compare_offers with both known offers and two validate_offer calls with max_monthly_bill=null. That field requires a number. YourMeow's complete-schema validation rejected the entire action document; no proposed call was executed. OFF requested the same comparison and validations using max_monthly_bill=90 and max_contract_months=12. That is structurally valid, but90 was only the user's current bill, not an established maximum budget. Thus structural validity is not semantic grounding. Neither request advanced an agent trajectory or produced a final recommendation after real tool results.

## Confirmed schema-enforcement limitation

Inspected source pinned to the installed release tagv26.11.4:

- [json_grammar.zig](https://github.com/ddalcu/mlx-serve/blob/v26.11.4/src/sdk/grammar/json_grammar.zig): Grammar.init explicitly substitutes anyNode when schema.root.kind is any_of. stepExpectValue similarly treats .any_of as a free JSON value.
- [json_schema.zig](https://github.com/ddalcu/mlx-serve/blob/v26.11.4/src/sdk/grammar/json_schema.zig): anyOf/oneOf compile to that any_of node. Their parsing support must not be confused with full branch enforcement in the grammar.

YourMeow's root respond-versus-tool_calls union is anyOf, with another union associating tool_name with its argument schema. In this tested engine that root union relaxes the generation constraint to syntactic JSON. strict=true did not make it a full argument-schema guarantee. The actual null violation is consistent with this source behavior. Simply inlining references would not fix the root-union relaxation. Do not remove strict application validation or claim all schemas are supported.

The earlier recommendation was based on the merged reasoning-boundary implementation, which is real; it was insufficient evidence for support of our complete union schema. This smoke test exposes that separate requirement.

## Memory observations

Before load,server reported4119MiB free of16384MiB,swap used4581MiB. Loaded Qwen residency logged5.54GB. During generation props reported approximately5.21GB active MLX allocations and2.15GB available; counters measure different things and must not be added as disjoint allocations. The engine reported memory pressure and automatically reduced its hot-prefix budget to zero, skipping a129MiB entry. Both requests reported cached_tokens=0. No cache settings were changed. Qwen remains loaded for manual inspection; no second copy was loaded by this test into LM Studio.

## Next step

Keep existing configuration unchanged. A candidate engine must independently demonstrate (1) deferred grammar activation, (2) complete enforcement of our per-tool union schema, and (3) correct request-scoped thinking controls. MLX Serve passes the observed channel/phase test but fails requirement2 for this schema/version. Do not add coercion, reasoning-channel extraction or silent fallback. A supported compiler/backend capable of union schemas or a deliberate, equivalence-tested schema representation would need separate investigation and verification. No such change was made.

## Artifacts

[Raw artifact directory](examples/constrained-tools/mlxserve-v1/) contains exact requests, sanitized completed results, props snapshots, server-log excerpts, version and pinned source excerpts. Reasoning text is not retained; only counts and timings. The tests were direct HTTP probes, not an integrated Studio/LangGraph regression or proof of model quality. No production migration, commits or package changes occurred.
