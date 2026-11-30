# YourMeow engineering lessons

Living notes for developers and technical interviews. Last reviewed: 2026-11-27.
These explain decisions and their costs, not just the features shipped.

## Contents

1. [Evidence and terminology](#evidence-and-terminology)
2. [Inheritance outside, composition inside](#1-inheritance-outside-composition-inside)
3. [A model connector is not an agent runtime](#2-a-model-connector-is-not-an-agent-runtime)
4. [Streaming is a protocol](#3-streaming-is-a-protocol)
5. [Ownership and optional dependencies](#4-ownership-and-optional-dependencies)
6. [Graph state and native orchestration](#5-graph-state-and-native-orchestration)
7. [Validation is not grounding](#6-validation-is-not-grounding-the-negocat-case-study)
8. [Safe tool execution and bounded runs](#7-safe-tool-execution-and-bounded-runs)
9. [Studio is a view of execution](#8-studio-is-a-view-of-execution)
10. [Recording without coupling](#9-recording-without-coupling)
11. [Privacy, recovery and replay](#10-privacy-recovery-and-replay)
12. [Consistency has a latency cost](#11-consistency-has-a-latency-cost)
13. [Preferences require valid comparisons](#12-preferences-require-valid-comparisons)
14. [Controlled prompting experiments](#13-controlled-prompting-experiments)
15. [Inspect invocations, not just events](#14-inspect-invocations-not-just-events)
16. [Trade-off summary](#trade-off-summary)
17. [Interview question bank](#interview-question-bank)
18. [Unresolved problems](#unresolved-problems-register)
19. [Verification jobs can share state](#15-verification-jobs-can-share-state)
20. [Dynamic model selection](#16-switching-models-is-configuration-not-a-new-conversation)

21. [PlanCat and future embedding routing](#plancat-advisory-planning-without-a-second-execution-protocol-m48)

## Evidence and terminology

**Observed** means a report, captured response, test or supplied incident describes it.
**Verified cause** requires direct evidence; a plausible explanation is a **hypothesis**.
**Preventive decision** addresses a risk without claiming that the failure happened here.
An alternative listed below is a design option, not a claim that we implemented or benchmarked it.

Reviewed sources include Git history (`9a4d1c2` foundation, `1f0367b` connector,
`eb19259` runtime, `5b75612` Studio, `207e158` sessions), current source/tests and:

- [Architecture](architecture.md), [runtime](runtime.md), [sessions](sessions.md), [preferences](preferences.md).
- [M3 verification](m3-verification.md), [Studio verification](studio-verification.md),
  [M4 verification](m4-verification.md), [M4.5 verification](m45-verification.md).
- [Latest reliability/observability report](reliability-observability.md) and its preserved
  [ablation observations](examples/reliability/). Synthetic test artifacts are not real human labels.

Existing reports support historical findings; this document does not claim to have rerun
every historical live experiment. The original run ID below was supplied by the user;
we did not query or modify their private session database to run this investigation.

## 1. Inheritance outside, composition inside

- **Milestone:** M1; preventive architectural decision.
- **Problem:** Child agents need reusable infrastructure and distinct domain behavior.
- **Observed behavior:** NegoCat supplies prompts/tools and consumes the public package;
  YourMeow does not import it. The facade delegates execution to injected objects.
- **Expected behavior:** New agents should not fork framework internals or change provider code.
- **Evidence:** [agent facade](../yourmeow/core/agent.py), [backend protocol](../yourmeow/core/interfaces.py),
  NegoCat `negocat/agent.py`, consumer tests and architecture dependency diagram.
- **Root cause:** This is a separation-of-responsibility problem, not a historical runtime defect.
- **Alternatives considered:** Copy infrastructure into each agent; use an inheritance hierarchy
  for providers; expose only a functional constructor.
- **Decision:** Inherit the public facade for prompt/tool hooks; compose backend, runtime and
  lifecycle dependencies internally. Dependency direction is `NegoCat → YourMeow`.
- **Trade-offs:** Familiar subclassing and replaceable services; child hooks must still honor contracts.
- **Verification:** Public subclass/mock tests and independent wheel-installed consumer tests.
- **Remaining limitations:** Extensions can violate contracts; Python inheritance is not a sandbox.
- **Interview explanation:** “Inheritance gives developers simple hooks. Composition keeps model,
  execution and storage choices replaceable.”
- **Potential follow-up questions:** Why not all inheritance? It couples unrelated service lifecycles.
  Why not copy code? Fixes would diverge across consumers.

## 2. A model connector is not an agent runtime

- **Milestone:** M2 → M3; preventive boundary, later essential to M4.5.
- **Problem:** Calling an LLM is different from completing a multi-step task.
- **Observed behavior:** LiteLLMBackend returns normalized text/tool requests. LangGraphRuntime
  validates and executes tools, appends results, and requests another completion.
- **Expected behavior:** A direct model call must not unexpectedly execute a proposed action.
- **Evidence:** [LiteLLMBackend](../yourmeow/backends/litellm.py),
  [graph](../yourmeow/runtime/graph.py), [candidate generator](../yourmeow/preferences/generator.py).
- **Root cause:** Provider connectivity and workflow control have different responsibilities.
- **Alternatives considered:** Direct SDK per provider; LangChain model clients; one backend
  that also runs an agent loop.
- **Decision:** LiteLLM centralizes provider translation; ExecutionBackend exposes normalized
  async model operations; AgentRuntime owns orchestration. Local endpoints remain explicit.
- **Trade-offs:** Fewer SDK-specific adapters, but LiteLLM versions and provider capabilities
  still need tests. A unified API does not make providers behaviorally identical.
- **Verification:** Transport-boundary tests, provider resolution, local LM Studio execution,
  and forbidden-runtime/tool tests during candidate generation.
- **Remaining limitations:** Ollama/cloud paths have deterministic coverage but limited live
  verification. Local requests never silently fall back to cloud; cloud credentials remain private.
- **Interview explanation:** “LiteLLM connects models. It does not decide when our Python tools
  execute or when a task ends.”
- **Potential follow-up questions:** Why not direct SDKs? More duplicated normalization.
  Why not put everything in LangGraph? Provider construction belongs behind the backend contract.

## 3. Streaming is a protocol

- **Milestone:** M2/M3; preventive reliability work, deterministic fragmented-call coverage.
- **Problem:** Provider chunks can split tool IDs, names and argument JSON across interleaved calls.
- **Observed behavior:** The connector accumulates per-index fragments, validates complete JSON
  only at completion, and emits normalized calls. Usage-only chunks need separate handling.
- **Expected behavior:** One logical call remains one call, with exact IDs and complete arguments.
- **Evidence:** [stream implementation](../yourmeow/backends/litellm.py),
  [normalization](../yourmeow/llm/normalization.py), [tests](../tests/test_llm.py).
- **Root cause:** Transport chunk boundaries do not match semantic message boundaries.
- **Alternatives considered:** Parse every fragment as JSON; buffer all text; restart a failed
  stream as a non-streaming request.
- **Decision:** Incremental text, indexed accumulation and completed-call validation. Bounded
  transport retries stop after any observable output. CancelledError is not swallowed.
- **Trade-offs:** More state and cleanup tests; no transparent recovery after partial delivery.
- **Verification:** Fragmented/interleaved calls, usage-only chunks, failure before/after output,
  timeout, cancellation and early-close tests. M2 live coverage was narrower than synthetic coverage.
- **Remaining limitations:** Framework stream closure does not prove server-side generation stopped.
  Abandoned async iterators require explicit closure; SDK pools are LiteLLM-owned.
- **Interview explanation:** “Retrying after partial speech or text could duplicate output. We
  preserve failure and cancellation instead of silently replaying a request.”
- **Potential follow-up questions:** Why not parse chunks immediately? JSON may be incomplete.
  Why preserve IDs? Tool-result protocol and traces depend on exact correlation.

## 4. Ownership and optional dependencies

- **Milestone:** M1/M2; design decision plus observed local installation issue.
- **Problem:** Reusing a backend must not let one agent close another agent's service.
- **Observed behavior:** Backends are borrowed by default; `owns_backend=True` transfers cleanup.
  The macOS environment repeatedly hid editable `.pth` files, producing missing-package imports.
- **Expected behavior:** Predictable resource cleanup and imports, including lightweight offline installs.
- **Evidence:** [agent lifecycle](../yourmeow/core/agent.py), [packaging](../pyproject.toml),
  [Studio installation notes](studio.md), M4/M4.5 wheel/import verification.
- **Root cause:** Ownership needs an explicit contract. The local import failure involved hidden
  editable-install artifacts, not framework dependency direction.
- **Alternatives considered:** Always own injected backends; eagerly import every optional SDK;
  patch sys.path to work around installation failures.
- **Decision:** Explicit ownership, lazy optional imports and regular local wheels in the affected
  consumer environment. Inspect imports from a neutral directory after reinstalling.
- **Trade-offs:** Lightweight base/mock use; more dependency-combination tests and rebuild steps locally.
- **Verification:** Base-isolation subprocess tests, wheel installs, pip checks and import locations.
- **Remaining limitations:** Shutdown during active borrowed work is not universally coordinated.
  Editable installation behavior on other environments should be checked rather than generalized.
- **Interview explanation:** “Injection alone is not enough: ownership must say who may close a resource.”
- **Potential follow-up questions:** Why no sys.path workaround? It hides packaging defects and stale code.
  Why extras? CLI inspection and mock use do not need model, graph or web stacks.

## 5. Graph state and native orchestration

- **Milestone:** M3; preventive execution design.
- **Problem:** Run model → tools → model with bounded, extensible transitions and isolated state.
- **Observed behavior:** A fresh StateGraph uses per-execution closures; state contains messages,
  response and counters, while backend/executable registry/credentials remain outside state.
- **Expected behavior:** Concurrent runs must not mix messages, and repeated nodes must not duplicate history.
- **Evidence:** [graph construction and state](../yourmeow/runtime/graph.py),
  [contracts](../yourmeow/runtime/models.py), [runtime tests](../tests/test_runtime.py).
- **Root cause:** Returning a complete message list through an append reducer would duplicate
  existing messages. This is a prevented error, not a claimed production incident.
- **Alternatives considered:** A conventional while loop; shared compiled graph with mutable services;
  append reducers for every message update.
- **Decision:** Native StateGraph nodes/conditional edges; complete lists replace state. build_graph
  is the native custom-node/routing extension, including future retrieval nodes.
- **Trade-offs:** Graph semantics and extension points instead of another custom loop; graph compilation
  per execution adds unisolated overhead. No benchmark establishes that LangGraph is faster.
- **Verification:** Multiple rounds/calls, correct protocol ordering, independent executions and custom graphs.
- **Remaining limitations:** No durable mid-graph checkpointing or automatic workflow resumption.
- **Interview explanation:** “We chose explicit, extensible graph control flow, while keeping state data
  serializable and service ownership outside the graph.”
- **Potential follow-up questions:** Why not cache compilation? Revisit with measurements and safe closures.
  Why no credentials in state? State is observable/recordable and must not carry secrets or callables.

## 6. Validation is not grounding: the NegoCat case study

- **Milestone:** M4 observations; reproduced in the pre-M5 reliability investigation.
- **Problem:** A valid model-generated argument can be unsupported by the conversation.
- **Observed behavior:** User: “My current internet bill is $90 per month.” Original prompt:

  > You are NegoCat, an AI agent that negotiates bills and services on behalf of users. Ask
  > about their goals and constraints before proposing a negotiation strategy.

  The supplied incident identifies run `883292e7-f472-41f4-92a7-a205962ef740`, model
  `liquid/lfm2.5-1.2b`, LM Studio, temperature 0, max output 512. It requested call
  `937675076`, `calculate_savings(current_bill=90,target_bill=0)`. Target had no schema default.
  The actual tool returned `monthly_savings=90, annual_savings=1080`; the next model turn
  received that result and described savings to zero.
- **Expected behavior:** Acknowledge the bill or ask the desired outcome/target; no invented target.
- **Evidence:** User-supplied incident metrics below; [M4 report](m4-verification.md),
  [M4.5 actual proposals](examples/preferences-live/recorded-comparison.json), and the
  new [baseline observations](examples/reliability/A.jsonl) independently reproduce target zero.

  | Supplied incident metric | Value |
  | --- | ---: |
  | Model/tool calls | 2 / 1 |
  | Model calls #1 / #2 | 848 / 706 ms |
  | Tool duration | 0.173 ms |
  | Total duration | 1.583 s |
  | Prompt/output tokens | 1,622 / 101 |

- **Root cause:** Confirmed: zero came from model output before execution; it was not a tool
  fallback or arithmetic error. Schema validation checks numbers, not conversational support.
  Tool correlation worked. Prompt wording, description quality and small-model capability
  are contributing hypotheses; ablations do not establish a sole cause. HTTP inspection found
  no forced tool-choice parameter; the model also generated ordinary text with tools available.
- **Alternatives considered:** Reject every zero; parse conversation with regex; add an LLM verifier;
  immediately fine-tune. None establishes a general, measured solution here.
- **Decision:** Improve prompt/descriptions, measure separate ablations and expose actual invocation
  inputs/outputs. Preserve supported zero. No new semantic verifier or special-case parser.
- **Trade-offs:** Small measured improvement without new inference calls; no enforcement guarantee.
- **Verification:** Four fixed 18-case model-only experiments; deterministic legitimate-zero/tool
  tests; normal runtime execution and read-only inspection. See latest report for remaining failures.
- **Remaining limitations:** Combined instructions still hallucinated target zero in the original case.
  Structural execution completion is not task success.
- **Interview explanation:** “The system executed the wrong question correctly. Arithmetic, JSON
  validation and tool IDs were correct; user intent and argument grounding failed.”
- **Potential follow-up questions:** Why allow zero? A confirmed free offer is legitimate.
  Could schema solve it? It can express numeric constraints, not prove what the user established.

### Separate other observed model failures

| Observation | Evidence | Interpretation |
| --- | --- | --- |
| After earlier $90 context, model used current=65,target=0 | M4 report steps 2–4 | Grounding failure despite retained history, not missing tool protocol |
| Correct 25/300 result followed by “$15 less each month” | Studio verification model-limitations paragraph | Final text contradicted the tool, not incorrect arithmetic |
| Fee-related explanation invented | Same historical report | Unsupported natural-language explanation; exact full sentence is not retained in that report |
| Both preference candidates proposed target zero with different temperatures | M4.5 actual comparison/audit | Sampling changes do not guarantee meaningful candidate diversity |
| Checklist asked for the already supplied current bill | M4.5 text comparison | Context use failure, despite exact retained input |
| Candidate stopped partway through a speed example | M4.5 text comparison, finish_reason=length | Output token limit, not transport silently dropping a completed response |

These are preserved observations, not rewritten ideal answers. A completed invocation indicates
infrastructure termination, not semantic correctness. Future evaluation must separately assess
intent, selection, structural validity, grounding, execution, final explanation and task outcome.

## 7. Safe tool execution and bounded runs

- **Milestone:** M3; preventive controls and deterministic verification.
- **Problem:** LLM arguments are untrusted and tools may have side effects.
- **Observed behavior:** Exact-name registry, strict JSON Schema without coercion, named-argument
  binding, JSON output checks, timeouts and categorized results. Calls execute sequentially.
- **Expected behavior:** Unknown/malformed calls do not execute; valid tools can return recoverable
  errors; runaway graphs stop before starting unbounded work.
- **Evidence:** [registry](../yourmeow/tools/registry.py), [executor](../yourmeow/tools/executor.py),
  [runtime limits/tests](../tests/test_runtime.py), [runtime documentation](runtime.md).
- **Root cause:** Structural validation, resource bounds and semantic grounding are different controls.
- **Alternatives considered:** Coerce strings to numbers; parallelize all tools; retry failures;
  execute a prefix of an oversized batch; rely only on LangGraph recursion limits.
- **Decision:** No coercion, sequential default, no automatic tool retries. Reject oversized batches
  before any tool starts, including when no model-call capacity remains to consume results.
  Explicit model/tool/time limits supplement the graph recursion ceiling.
- **Trade-offs:** Predictable ordering and fewer duplicate side effects; lower potential parallel throughput.
- **Verification:** Unknown/missing/wrong/extra arguments, errors/timeouts, repeated malformed calls,
  batch/model/run limits, tool correlation, async cancellation and no automatic retry tests.
- **Remaining limitations:** Cancelling a synchronous asyncio.to_thread wait does not stop the
  underlying function. There is no rollback or exactly-once side-effect guarantee. The executor
  has no injected context-aware policy today; native custom tool-node replacement exists.
- **Interview explanation:** “A retry is not harmless when the first attempt may already have acted.”
- **Potential follow-up questions:** How can a consumer enforce context policy? Use a custom native
  node today; a future optional pre-execution policy hook should run after schema validation and
  return a structured allow/deny result. It is proposed, not implemented here.

## 8. Studio is a view of execution

- **Milestone:** M3.5; initial connection-lifecycle limitation, later changed by M4.
- **Problem:** Expose streaming execution without creating a second agent loop in the web server.
- **Observed behavior:** FastAPI/WebSockets forward runtime events and cancellation. Initial temporary
  conversations belonged to a connection and disappeared on disconnect/refresh.
- **Expected behavior:** Chat reflects actual runtime state; persistence must retain complete protocol history.
- **Evidence:** [server](../yourmeow/studio/server.py), [frontend reducer](../apps/studio/src/state.ts),
  [Studio report](studio-verification.md), browser/session tests.
- **Root cause:** Rendered assistant text omits structured tool calls/results and cannot reconstruct
  valid model history. Connection-local maps cannot survive process/browser lifecycles.
- **Alternatives considered:** HTTP-only polling for every token; reimplement orchestration in the
  server; reconstruct model context from Markdown; persist all frontend display state.
- **Decision:** WebSocket events/commands for active chat, REST for retained records. Runtime owns
  execution; M4 SessionService owns valid history. Ignore stale run/request IDs and disable duplicates.
- **Trade-offs:** Explicit transport/state synchronization; no durable active-run reconnect/resume.
- **Verification:** Duplicate/stale event tests, tool cards, Markdown safety, cancellation,
  independent sessions and browser refresh/restart tests.
- **Remaining limitations:** Intermediate model text remains provisional. Tool-request fragments and
  private observer inputs are not ordinary transport data. Provider IDs alone can repeat across turns.
- **Interview explanation:** “A chat transcript is a view; model history is a structured protocol.”
- **Potential follow-up questions:** Why HTTP for details? They are read-only records, not live control.
  Why not speak every streamed delta? A tool-calling turn is not certified final output.

## 9. Recording without coupling

- **Milestone:** M4; observed loss of temporary history/traces motivated persistence.
- **Problem:** Diagnose runs after restart and provide reusable data for later evaluation.
- **Observed behavior:** ExecutionContext sends the same events to SessionRecorder for run and
  stream. SessionService manages session/turn/run lifecycle; repositories own persistence.
- **Expected behavior:** CLI and future voice use recording without depending on Studio or SQL in graphs.
- **Evidence:** [recorder](../yourmeow/sessions/recorder.py), [service](../yourmeow/sessions/service.py),
  [repository](../yourmeow/sessions/repository.py), [schema](sessions-schema.sql), M4 report/tests.
- **Root cause:** Temporary runtime events were insufficient for durable failure inspection.
- **Alternatives considered:** Persist from LiteLLM, tools or Studio only; store a single opaque session blob;
  install an ORM/PostgreSQL immediately.
- **Decision:** Observer → policy → repository; distinct sessions/tasks/turns/runs/invocations/tools/events.
  SQLite is the local backend; MemoryRepository supports isolated tests. Versioned payloads coexist
  with relational foreign keys, order indexes and transactional updates.
- **Trade-offs:** Readable queryable records and replaceable storage; more relationships and migrations.
- **Verification:** Both adapters, foreign-key cascades, ordered protocol, concurrency, reopen,
  migration rollback and actual M4→M4.5 preservation tests.
- **Remaining limitations:** Single writer process, no multi-user server, no durable graph checkpoint.
- **Interview explanation:** “Recording is an observer of execution, not part of the graph's SQL logic.”
- **Potential follow-up questions:** Why SQLite? Local deployment simplicity and transactions.
  When PostgreSQL? Multi-process writers, many users or stronger operational requirements.

## 10. Privacy, recovery and replay

- **Milestone:** M4/M4.5; preventive privacy and recovery decisions.
- **Problem:** Persist failures without leaking secrets or corrupting future model context.
- **Observed behavior:** Off records nothing persistently; metadata retains counters/status, not
  transcripts; full retains policy-cleaned protocol. Failed/cancelled runs preserve traces but do not
  enter successful active context. Startup marks abandoned running records interrupted.
- **Expected behavior:** Recording stays opt-in; replay never repeats real actions; privacy restrictions
  remain true in restoration, inspection and exports.
- **Evidence:** [policy](../yourmeow/sessions/policy.py), [replay/export](../yourmeow/sessions/export.py),
  session privacy/recovery tests, M4/M4.5 reports.
- **Root cause:** Execution history includes incomplete attempts; active model context requires complete
  assistant-tool protocol sequences. These are not the same dataset.
- **Alternatives considered:** Always record everything; append failed partial messages; restart tools
  after a crash; treat replay as a fresh model/tool run.
- **Decision:** Separate context from history; redaction before storage; content-completeness flags;
  read-only event replay; no automatic resumption. Credentials excluded from snapshots/fingerprints.
- **Trade-offs:** Redacted/metadata sessions cannot support exact restoration or model-input comparisons.
- **Verification:** Missing-content semantics, credential/redaction checks, offline replay with no model
  calls, cancelled/failed/interrupted records and context restoration tests.
- **Remaining limitations:** Best-effort text redaction; a fingerprint is not anonymization. Logical
  SQLite deletion does not guarantee forensic erasure from WAL, backups or existing exports.
- **Interview explanation:** “A crash tells us execution was interrupted, not that an external action
  never occurred. We preserve uncertainty and do not re-execute it.”
- **Potential follow-up questions:** Is replay resumable execution? No, only historical viewing.
  Can metadata train a model? Not when the required input/output content was intentionally omitted.

## 11. Consistency has a latency cost

- **Milestone:** M4; measured deterministic local benchmark.
- **Problem:** Persist ordered events without silent loss or an unbounded queue.
- **Observed behavior:** Recorder awaits storage writes; streaming emits more events and costs more.

  | Execution path | Off median | Metadata median | Full median |
  | --- | ---: | ---: | ---: |
  | Non-streaming | 2.729 ms | 8.676 ms | 9.586 ms |
  | Streaming | 3.233 ms | 20.447 ms | 21.712 ms |

- **Expected behavior:** Ordering/finalization are reliable; overhead is measured rather than called negligible.
- **Evidence:** [M4 benchmark methodology and raw artifact links](m4-verification.md#performance-baseline):
  3 warmups + 30 measured runs per mode/path, synchronous arithmetic tool, 10 versus 39 events.
- **Root cause:** Awaited async SQLite operations introduce backpressure; these measurements do not
  isolate every individual overhead or represent production audio workloads.
- **Alternatives considered:** Unbounded fire-and-forget tasks; bounded queue/batching with flush policy.
- **Decision:** Await writes initially, with observable recording failure separate from agent success.
- **Trade-offs:** Simpler ordering and shutdown consistency versus slower event delivery under I/O pressure.
- **Verification:** Deterministic benchmark, storage failure/cancellation tests and terminal-record checks.
- **Remaining limitations:** Rebenchmark real token rates/filesystems/concurrency during M5. Buffered
  recording would need capacity, backpressure, terminal-event priority and explicit flush semantics.
- **Interview explanation:** “Async I/O avoids blocking the thread, but awaiting it still adds latency
  to the critical path. We chose consistency first and measured the cost.”
- **Potential follow-up questions:** Why not optimize immediately? No voice deadline existed yet.
  What does DB+WAL size mean? Aggregate page history, not per-run logical payload or transcript size.

## 12. Preferences require valid comparisons

- **Milestone:** M4.5; observed poor/identical candidates and preventive dataset design.
- **Problem:** Recording a failure is not a chosen/rejected preference, nor a model improvement.
- **Observed behavior:** Two different-temperature live candidates both proposed unsupported target zero.
  IDs differed, but semantic outputs were identical. A separate text candidate was truncated.
- **Expected behavior:** Same input, meaningful alternatives, explicit human decision and preserved provenance.
- **Evidence:** [Preference Lab report](m45-verification.md), [generator](../yourmeow/preferences/generator.py),
  [service](../yourmeow/preferences/service.py), [export](../yourmeow/preferences/export.py).
- **Root cause:** Sampling configuration does not guarantee useful diversity. Comparing changed prompts
  is an ablation, not an ordinary same-context DPO pair.
- **Alternatives considered:** Full agent trajectories with live tools; label by screen position;
  call an automated judge; flatten every tool call into text for a trainer.
- **Decision:** Model-only sequential generation with identical canonical messages/tools. Store stable
  UUIDs and randomized persistent order; hide provenance while labeling; atomic revisioned updates.
  Human, future AI and synthetic verification provenance remain distinguishable. Native exports retain
  tools; conservative DPO exports are text-only. Ties/skips/neither/incomplete/identical pairs are excluded.
- **Trade-offs:** Safe local collection with fewer memory spikes; no trajectory-level rewards or tool-aware
  universal trainer format. Provider chat templates may tokenize equivalent canonical input differently.
- **Verification:** Forbidden executable/runtime tests, exact-context audits, reversed-order labels,
  CAS edits, default synthetic exclusion, native/DPO orientation, migration and source cascade tests.
- **Remaining limitations:** Human labels can be poor; no DPO training or quality guarantee. Source session
  deletion removes derived records; downloaded exports remain separate copies. JudgeCat is future work.
- **Interview explanation:** “We collect auditable preferences, not automatically valid training data.
  A tool proposal in a candidate is data, never permission to execute.”
- **Potential follow-up questions:** Why blind order? Reduce identity/position bias, not eliminate it.
  Why exclude tool context from DPO? A lossy trainer representation can silently teach the wrong protocol.

## 13. Controlled prompting experiments

- **Milestone:** Pre-M5 reliability improvement; live observations on one 1.2B checkpoint.
- **Problem:** Separate prompt, tool descriptions and tool-choice configuration as possible influences.
- **Observed behavior:** 18 fixed cases × four configurations, one pass each, temperature 0/max512.
  SDK and local HTTP bodies omitted tool_choice throughout. Text-only answers were possible.
- **Expected behavior:** Fewer unsupported calls while preserving complete calculations and legitimate zero.
- **Evidence:** [exact prompts/schemas/outputs](examples/reliability/), NegoCat
  `examples/evaluate_reliability.py`, [methodology/report](reliability-observability.md).

  | Experiment | Expected selection /18 | Established arguments /9 | Unnecessary calls /9 | Relevant clarification /6 | Mean input/output tokens | Median ms |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: |
  | A original/original | 13 | 8 | 5 | 1 | 763.9 / 39.7 | 590.4 |
  | B prompt only | 13 | 9 | 5 | 1 | 863.9 / 51.0 | 697.1 |
  | C descriptions only | 13 | 9 | 5 | 1 | 1112.9 / 49.9 | 620.8 |
  | D combined | 14 | 9 | 4 | 2 | 1212.9 / 51.9 | 637.9 |

  Selection checks expected tool names/count, including no-tool cases. Arguments check nine
  fully specified action inputs. Clarification is transparent inspection of six missing-information
  cases, not an LLM judge or human preference label. Final response/task success is unavailable for
  model-only ablations; separate end-to-end observations do not fill those cells retroactively.
- **Root cause:** Confirmed modest observed differences; no statistical or sole-cause claim. Baseline
  also invented a 12-month contract in budget validation. Combined still failed the original input.
- **Alternatives considered:** Change all variables together; few-shot patches for exact test strings;
  immediate fine-tuning; silently force tool_choice or retry failed cases until success.
- **Decision:** Retain D as the best measured small-set baseline, preserve all failures and exact
  prompt/tool fingerprints. No special-case parser, semantic verifier or extra inference step.
- **Trade-offs:** +449 mean input tokens versus A; observed +47.4 ms median. Ordered experiments,
  local prefix caches and short outputs confound causal latency conclusions. D is not guaranteed better.
- **Verification:** Raw rows include messages, model config, normalized response, wire allowlist,
  finish reason, tokens and measured duration; offline scoring is reproducible without generating again.
- **Remaining limitations:** Tiny development set, one pass/checkpoint/order; no unseen held-out live
  confirmation or significance. Semantic guardrails and broader evaluation remain future work.
- **Interview explanation:** “Prompting is a cheap, measurable baseline before training. Ablation showed
  some benefit, but also proved the main hallucination remained.”
- **Potential follow-up questions:** Why not fine-tune now? First define failure categories and valid data.
  What next? Held-out paraphrases, repeated trials, model comparisons and explicit side-effect policies.


### 2026-11-27 follow-up: Qwen 9B with the same combined context

A separate one-pass [18-case Qwen evaluation](qwen-evaluation.md) used the exact same D
messages/tools, temperature 0 and max512. It produced **0/9 unnecessary calls**, **0/5
unsupported proposed calls** and relevant clarifications on all six missing-information
cases, including the original bill statement. Strict expected-tool selection remained
14/18: two offer-name clarifications and two direct budget answers were scored as misses.
The five proposed calls were grounded, including the legitimate zero offer. Median request
duration was 8019.7ms versus the prior Liquid D's 637.9ms; this is observational and not a
controlled timing study. No tools ran, so final tool-assisted task success was not measured.
The original Liquid failures remain historical evidence, not silently replaced by Qwen's
results. This also shows why tool-call compliance, argument grounding and task success need
separate metrics, and why required incidental schema fields such as offer names can trigger
extra clarification. No prompt/schema change or scorer adjustment was made for this run.

## 14. Inspect invocations, not just events

- **Milestone:** Post-M4.5 observability improvement; observed diagnostic gap.
- **Problem:** Generic “Model started/completed” events hid actual inputs, outputs and tool-result paths.
- **Observed behavior:** M4 already retained details but the timeline required manual JSON export inspection.
- **Expected behavior:** Expand each model call and see exactly what was retained, with IDs, roles,
  proposals/results, metrics and observed transitions; read historical data without executing anything.
- **Evidence:** [Trace UI](../apps/studio/src/components/Trace.tsx),
  [grouping](../apps/studio/src/components/invocations.ts), [existing run API](../yourmeow/studio/sessions.py),
  latest report/screenshots and new backend/frontend/browser tests.
- **Root cause:** Presentation did not expose available recorded data; no second recording system was needed.
- **Alternatives considered:** New trace database; send private observer input in every WebSocket event;
  infer tool execution by parsing assistant text.
- **Decision:** Read existing run records when opening details; poll while active; group by invocation UUID
  and execution UUID, not provider ID alone. Inputs are exact retained messages; metadata/off stay limited.
  Optional content-free SDK request provenance has backward-compatible defaults. Raw events remain available.
- **Trade-offs:** Simple reuse, but full run details load when the panel opens rather than per individual
  expansion; large traces may need finer pagination. Live temporary events cannot reveal uncaptured inputs.
- **Verification:** Reused IDs, multiple rounds, failed/rejected tools, private/old records, stale fetches,
  expand/copy/raw views, live model inputs, refresh and read-only audit counters.
- **Remaining limitations:** Observed node sequence is not hidden reasoning or proof of every custom graph
  edge. Unknown metrics/provider defaults display unavailable. Completed is not a semantic-success badge.
- **Interview explanation:** “Observability tells us where a failure arose: model intent, provider,
  runtime validation, tool, storage or final explanation. It does not explain the model's hidden reasoning.”
- **Potential follow-up questions:** Why IDs beyond tool_call_id? Providers can reuse IDs across turns.
  Can we inspect off-mode history? No, we cannot reconstruct information never retained.

## 15. Verification jobs can share state

- **Milestone:** Reliability/observability verification; observed local test failure.
- **Problem:** Run frontend builds and backend checks efficiently.
- **Observed behavior:** A Python Studio test raised missing `dist/assets` while a concurrent
  Vite build was replacing generated assets. Serial verification passed.
- **Expected behavior:** Verification jobs should not invalidate each other's inputs.
- **Evidence:** The latest report records the StaticFiles directory failure and successful
  subsequent 154-test runs on both Python versions.
- **Root cause:** The jobs shared generated files and were not truly independent; no persistent
  application defect was established by this transient failure.
- **Alternatives considered:** Hide the test failure; change production asset handling solely
  for verification; isolate each job's build output.
- **Decision:** Order build completion before dependent Studio tests, preserving the real check.
- **Trade-offs:** Slightly less parallelism versus reliable interpretation of results.
- **Verification:** Completed the build, then reran both full backend suites successfully.
- **Remaining limitations:** CI/local jobs sharing mutable output paths need the same discipline.
- **Interview explanation:** “Parallel commands are safe only when their files and services are
  independent. A flaky failure can come from the verification environment itself.”
- **Potential follow-up questions:** Did we weaken the test? No; it passed against completed assets.
  How scale CI? Isolate workspaces/outputs or express dependencies explicitly.

## Trade-off summary

| Decision | Alternative | Why selected | Trade-off | When to reconsider |
| --- | --- | --- | --- | --- |
| Public inheritance/internal composition | Deep inheritance or copied framework | Simple child hooks, replaceable services | Contract discipline | Extension friction measured |
| LiteLLM | Direct SDKs | Shared provider normalization | Upstream compatibility/capability variance | Missing critical provider features |
| Separate runtime | Connector-owned agent loop | Model-only safety and reusable workflows | Extra explicit interface | Preserve boundary even if implementation changes |
| LangGraph | Custom while loop | Native graph routing/extensions | Dependency and compile cost | Profile a concrete bottleneck |
| Fresh graph per run | Shared compiled graph | Isolated closures/state | Compilation overhead unisolated | Safe caching backed by tests/measurement |
| Strict schema/no coercion | Convenient argument conversion | Reject malformed untrusted input | More recoverable errors | Explicit consumer normalization, not hidden coercion |
| Sequential tools | Parallel execution | Side-effect ordering and safe default | Latency | Explicit independent tools and measured benefit |
| No automatic tool retry | Automatic retries | Avoid duplicate side effects | Model/user recovery required | Explicit idempotency contracts |
| SQLite | PostgreSQL | Local setup and transactions | Single writer/process | Multi-user/concurrent writers |
| Awaited persistence | Buffered queue | Ordered writes, simple flush semantics | Measured backpressure | M5 latency budgets/token volume |
| Off/metadata/full | Always full | Privacy and explicit content retention | Some history cannot restore | User chooses a new recording policy |
| Offline replay | Automatic rerun | No repeated actions | No continuation | Separate controlled evaluation environment |
| Model-only preferences | Full trajectories | No tool side effects, exact shared context | No trajectory reward comparison | Simulator/controlled environment exists |
| Native + text-only DPO | Lossy universal export | Preserve tools and honest compatibility | Excluded tool pairs | Verified tool-aware chat templates/trainers |
| Prompt ablation first | Immediate post-training | Cheap baseline and failure taxonomy | Limited improvement | Reliable datasets and measured held-out benefit |
| Small local model | Larger/cloud model | Local iteration/privacy/cost control | Observed capability limits | Explicit authorization and quality/latency comparisons |

## Interview question bank

1. **Why LangGraph?** Explicit conditional graph flow and native extension/composition, not a claim
   that it is faster than a loop. Model connectivity stays separate.
2. **Why was LiteLLM insufficient?** It normalizes model calls; our runtime must validate/execute
   tools, feed results back, bound execution and expose lifecycle events.
3. **Most interesting failure?** A bill statement became an unsupported target-zero calculation.
   The tool and arithmetic were correct while the task interpretation was wrong.
4. **Why did schema validation not stop it?** Zero was a valid number. Schema has no evidence of
   which values the conversation established.
5. **Execution versus task success?** Completed means control flow terminated normally; task success
   requires separate correctness/intent criteria.
6. **How are tools correlated?** Preserve assistant/tool IDs; recording keys also include run and
   invocation, with unique execution UUIDs to handle provider ID reuse.
7. **Prevent infinite loops?** Explicit model/tool/batch/time limits plus a graph recursion ceiling;
   oversized batches stop before side effects.
8. **Why no tool retries?** A timeout can occur after an action happened. Retrying can duplicate it.
9. **Cancellation?** Propagate task cancellation, close streams and stop transitions. Sync worker
   threads and server inference may continue; no false immediate-stop guarantee.
10. **Why SQLite?** Transactional local persistence without database deployment; replaceable repository.
11. **Restore after restart?** Full retained successful structured protocol restores context;
    metadata/redacted content may not support it. Abandoned runs become interrupted, not resumed.
12. **Avoid side effects in replay?** Replay iterates stored events and never calls model/tools.
13. **Failed/interrupted runs?** Retain traces/status/errors, exclude invalid partial protocol from
    future context, never infer that no external side effect occurred.
14. **Recording overhead?** M4 full medians were 9.586 versus 2.729 ms non-streaming and 21.712
    versus 3.233 ms streaming in deterministic local runs, not production audio benchmarks.
15. **Protect sensitive data?** Opt-in modes, pre-storage redaction and credential exclusion;
    generic free-text redaction is best effort, not guaranteed anonymization.
16. **Valid preference pairs?** Same canonical ordered messages/tools, completed distinct candidates,
    stable chosen/rejected IDs, explicit source and label provenance.
17. **Why no tools during preference generation?** It calls the model backend directly; tools are
    schemas, never executable registry entries in the generation boundary.
18. **Why blind labeling?** Reduce identity and position bias. Stable randomized order prevents
    left/right changes from corrupting stored orientation; it is not a double-blind clinical study.
19. **Why prompting before fine-tuning?** Establish inexpensive controlled baselines and failure
    categories before collecting/optimizing a training objective.
20. **Thousands of users?** Reconsider authentication, process isolation, database writers,
    queues/limits, pagination and operational monitoring. None is claimed implemented here.
21. **What changes with voice?** Time-to-first-token/audio deadlines, interruption semantics and
    recording backpressure matter more. Provisional model turns must not automatically be spoken.
22. **How evaluate reliability?** Held-out cases/paraphrases, repeated controlled trials, separate
    selection/grounding/tool/final-task metrics, honest denominators and preserved failures.

## Unresolved problems register

| Problem | Severity | Current mitigation | Remaining limitation | Future milestone |
| --- | --- | --- | --- | --- |
| Semantic argument grounding | High | Prompt/schema descriptions, inspection, strict structure | Unsupported numeric arguments still execute | Consumer policy/evaluation before side-effecting production tools |
| Premature tool selection | High | Combined prompt baseline | Original bill statement still triggered a tool | Broader evaluation/model comparison |
| Incorrect final explanations | High | Actual results/traces preserved | No semantic final-answer verifier | MeowEval/JudgeCat, controlled training later |
| Small local model capability | High | Explicit limitations, no fabricated corrections | Poor grounding despite instructions | Authorized model comparison |
| Candidate diversity | Medium | Independent calls/configs, identical-output exclusion | Temperature can yield identical poor outputs | Preference generation experiments |
| Best-effort redaction | High | Modes, configured fields/patterns, known-secret masking | Arbitrary text secrets may remain | Privacy hardening |
| Server-side inference cancellation | Medium | Close stream/cancel task | Immediate server stop unverified | M5 interruption testing |
| Sync tool cancellation | High for side effects | Timeouts, no new transitions/retries | Running thread cannot be forcibly stopped | Tool-specific cooperative cancellation/isolation |
| Recording backpressure | Medium now, high for voice | Awaited ordered writes, baseline measurements | Voice/token-rate latency untested | M5 |
| Single-process SQLite | Medium for scaling | Writer lease, transactions | Not a multi-user deployment | Later storage/backend operations |
| Tool-aware DPO compatibility | Medium | Native exports, explicit DPO exclusions | No universal tool chat template | MeowTrain/verified trainer formats |
| Real-time voice latency | Unmeasured | Small prompt baseline and measured text timings | No audio runtime implemented | M5 |

## 16. Switching models is configuration, not a new conversation

- **Milestone:** 2026-11-27 incremental post-M4.5 Studio improvement.
- **Problem:** Offer local models without a hardcoded catalogue or lost conversation context.
- **Observed behavior:** LM Studio listed both Liquid 1.2B and Qwen 9B. A live switch retained
  the synthetic phrase, and M4 recorded the two distinct requested/reported identifiers.
- **Expected behavior:** New settings apply to later invocations; existing context stays intact.
- **Evidence:** [Model switching implementation/verification](model-switching.md), model API,
  settings tests, runtime recording test and saved-conversation browser test.
- **Root cause:** Agent metadata's default model is not the current selection; recorder snapshots
  also contain fields that must not be echoed blindly as public browser settings.
- **Alternatives considered:** Hardcode two IDs; clear history when switching; treat every listed
  model as loaded; reject custom IDs missing from a discovery snapshot.
- **Decision:** Discover `/v1/models`, preserve a custom input, retain per-run selection and filter
  restored public settings. Reuse existing backend and recording flow.
- **Trade-offs:** Fresh metadata requires a request and can become stale; JIT-visible models may
  load only when inference starts, and some listed models may not support chat.
- **Verification:** Offline routing/privacy/context tests plus actual Liquid→Qwen conversation,
  refresh restoration and a clearly failed nonexistent model.
- **Remaining limitations:** Discovery is not a capability or readiness guarantee. A model switch
  can change behavior despite identical conversation history. No semantic-quality claim follows.
- **Interview explanation:** “Model selection is per-execution configuration; conversation state
  and provenance must remain independent of the selected checkpoint.”
- **Potential follow-up questions:** Why not whitelist the discovery response? It may be stale and
  custom aliases remain useful. Why preserve reported IDs? Providers can resolve requested names.

## Maintaining these lessons

Preserve earlier failures even when later work resolves them. Add dated evidence and status
changes, distinguish a new observation from a causal conclusion, and update the unresolved
register when verification changes. Keep real secrets/transcripts out of these notes. The
repository's [AGENTS.md](../AGENTS.md) requires meaningful future lessons to be recorded here.

## M4.6 — Measure the observable boundary before tuning the engine

**Milestone:** M4.6, 2026-11-27. **Problem:** Qwen's reliable clarifications were much slower than Liquid, and a client total did not explain why. **Observed behavior:** fresh 18-case medians were 7897.3ms for Qwen default, 2331.7ms with explicit thinking off and 582.4ms for Liquid. Qwen reported mean reasoning tokens falling from 150.9 to zero. Liquid still invented unsupported amounts. **Expected behavior:** reduce unnecessary inference work without concealing quality failures.

**Evidence:** [benchmark report](inference-benchmark-report.md), [raw observations](examples/inference/m46-2026-11-27), [profiling tests](../tests/test_inference.py). **Root cause:** reported reasoning work is a supported contributor, not a complete explanation for every latency spike. Both models reported resident yet first-use requests reached 4.9s/13.2s; paging/cache/other contention remain hypotheses. `chat_template_kwargs.enable_thinking=false` was accepted but ignored. An accepted parameter is not evidence that an engine honored it.

**Alternatives considered:** automatically disable thinking everywhere, expose arbitrary engine kwargs, change prompts, add a request scheduler, or infer prefill time from total latency. **Decision:** optional provider-validated thinking controls, numeric source-labeled metrics, a backend wrapper and reproducible finite workloads. No defaults or prompts changed. **Trade-offs:** capability discovery adds an initial metadata request; a bounded per-backend cache reduces repeats, but fresh Studio agents may each discover once. Strict support checks reject unknown controls. Client timing cannot identify all engine internals.

**Verification:** unchanged 18-case inputs/tools/scorer, separate generation-cap microbenchmarks, Python/Studio regression tests and an actual persisted tool loop in the UI. The optimized evaluation proxy initially failed catalogue GETs; those failures were preserved and the harness fixed, rather than discarding bad model outputs. **Remaining limitations:** small development set, nonrandomized blocks, missing server cache/queue/prefill details, ambient memory pressure, no controlled true-cold unload and no verified alternative quantization/draft.

**Interview explanation:** “I separated client measurements from provider claims. Disabling thinking reduced Qwen's measured median by about 70% on our small regression set without introducing unsupported calls. I did not claim that total latency was prefill or that a setting worked merely because HTTP accepted it.”

**Potential follow-up questions:**

- **What are prefill and decode?** Prefill processes the input context; decode generates successive output tokens. Client total includes other work, so we need explicit engine timings to separate them.
- **Does prefix caching cache an answer?** No. KV reuse can avoid recomputing a shared input prefix while still generating a new response. Response caching returns a prior completion; ours remains disabled.
- **Why not increase concurrency?** In four short requests, concurrency 2 doubled median per-request latency and did not improve aggregate throughput. That is a throughput experiment, not an optimization for single-user voice latency.
- **What does quantization buy?** Smaller weight/cache representations may reduce memory bandwidth and residency costs but can affect quality. We only had one installed quantization per model and did not claim a controlled comparison.
- **Why not speculative decoding?** It needs a compatible draft and engine support. Its benefit depends on acceptance and verification costs; neither was established locally.
- **What is the profiling overhead?** A deterministic local mock measured about 4.46µs added median without memory sampling, roughly 87µs with boundary samples. These are not production voice measurements.
- **Can a zero reasoning count prove thinking is disabled internally?** It is provider-reported evidence, not inspection of private computation. We retain the requested setting and observed count separately and never store hidden reasoning text.

Reconsider recording backpressure, model residency and time to first *visible* output during M5. The live optimized UI still showed a 15.6s first-use run; warm medians must not conceal it.

### Follow-up: consumer defaults versus framework defaults

NegoCat now explicitly defaults its verified LM Studio `qwen/qwen3.5-9b` configuration to thinking off, based on the M4.6 observations above. YourMeow's ModelConfig and provider defaults remain unchanged. NegoCat leaves Liquid and unverified models/providers alone; accepting a generic thinking option is not evidence that every model supports it. Explicit caller inference settings, including an explicit provider-default `None`, take precedence. Studio registration uses the same consumer configuration so its initial displayed setting agrees with the request. This is a consumer policy, not a framework-wide optimization guarantee. NegoCat's offline regression verifies default selection, overrides and caller configuration immutability; no new live-quality claim is made.

NegoCat's Qwen testing preset was subsequently raised to 4096 output tokens, a 180-second model request timeout and a 300-second Studio runtime deadline (temperature stays zero). These limits allow longer diagnostic runs; they are not inference optimizations and can worsen response latency. YourMeow's defaults and other model presets remain unchanged. Explicit caller settings still win; restored conversations can retain earlier explicit token settings. Offline consumer tests verify the preset and overrides; no new live performance claim accompanies this change.

## M4.6.1 — Separate phase control from reasoning quality

**Milestone:** M4.6.1. **Problem:** user-reported complex negotiation runs suggested off helped tools while on helped final prose, but token budgets and timeouts differed. **Observed behavior:** these manual observations were confounded; their exact prompt was unavailable. In the new controlled first task, off/on planning both performed real tool work but ignored an explicit `finish_planning` signal and returned prose prematurely. Another on-planning run exhausted4096 tokens. **Expected behavior:** an explicit validated phase decision should gate a separate tool-disabled synthesis call.

**Evidence:** [adaptive reasoning report](adaptive-reasoning-benchmark-report.md), versioned fixtures/raw invocations, [phase-routing tests](../tests/test_phased.py). **Root cause:** failure to follow the new control protocol is observed; why the model ignored it is not established. More thinking is not a reliable arithmetic or protocol guarantee. **Alternatives considered:** identify “the final call” in hindsight, silently retry the planner, force all text responses into synthesis, or change prompts between configurations. **Decision:** an opt-in native graph with explicit control-tool transition and no tool execution in synthesis, keeping the production loop unchanged and evaluating it separately. A failed transition stays failed. **Trade-offs:** one additional model call/control action at minimum and an extra protocol the model can fail.

**Verification:** deterministic off/on assignment, valid and invalid transitions, prior-turn phase isolation, synthesis tool rejection, cancellation, empty/truncated failure reporting and consumer-owned model availability. Live evidence and pending status are maintained in the report. **Remaining limitations:** small local model, finite8192-token context, approximate preflight token estimator, limited sample count and subjective final-prose inspection.

**Interview explanation:** “We cannot know a future model completion is final before it runs. I introduced an explicit planning-completion protocol for the experiment and compared it with the original loop. That lets us see whether an apparent adaptive-reasoning failure is actually a phase-control failure.”

**Potential follow-up questions:**

- **Why not automatically retry a failed planner?** It changes the experiment, adds latency and can repeat side effects. We retain unsuccessful trajectories instead.
- **Is a completed HTTP response a successful answer?** No. Empty or output-budget-exhausted responses now fail the agent run with a structured category; their raw output and finish reason remain inspectable, and incomplete turns stay outside active model context.
- **Why keep Qwen restriction out of the framework?** It is NegoCat's current development policy. Generic Studio accepts an optional registration allowlist; other consumers can use unrestricted providers/models.
- **Can these trajectories become DPO pairs directly?** No. Different phases/trajectories have different contexts. Only exact shared-context invocation alternatives can form ordinary pairs; replaying recorded tools would be unsafe.

### Completed M4.6.1 evidence

One balanced20-execution repetition plus five original-loop comparisons is now recorded. No experimental configuration passed a complete task. Three synthesis invocations did occur: A/C on the first correction turn (both correct), and A on recovery (incorrect first-year horizon and incremental-savings explanation). Other trajectories failed protocol control, returned empty output, exhausted4096 output tokens or reached the10-call bound. The original OFF loop completed all five at runtime but only recovery passed the full quality rubric (1/5). Tool inputs in the corrected conversation were current and grounded; wrong prose was not a session-restoration bug.

Requested mode and observed reasoning counts must stay separate. Faster failure is not a voice-latency improvement. The measured conditional Pareto points B/C among experiments are not successful production policies; the original OFF loop dominates on the selected descriptive success/argument/latency coordinates. Keep the existing loop and OFF default, then make the experimental completion protocol reliable before drawing adaptive-router conclusions. Raw outputs, failed trials, exact-context fingerprints and attributed Codex reviews remain available; no human preference labels or training examples were invented.

A further measurement lesson: the proxy tokenizer underestimated the largest prompt (1999 estimated versus3229 provider-reported tokens). All observed prompts plus4096 output reservation still fit8192 context, but a512-token margin is not a proven conservative bound. Future larger-context admission needs engine-matched tokenization or an actual upper bound. Do not silently truncate history to make a benchmark pass.

## M4.7.1 — Isolate a model decision before evaluating a router

**Milestone:** M4.7.1. **Problem:** M4.6.1 mixed reasoning-mode assignments with a planning-completion protocol that often failed. **Observed behavior:** model inputs and tool work could be useful while the extra phase transition failed; these trajectories could not establish whether synthesis thinking helped. **Expected behavior:** compare OFF/ON on the same retained original-loop decision without new orchestration or side effects.

**Evidence:** [controlled replay report](offline-reasoning-evaluation-report.md), versioned cases/results/inspection and integrity checks under `docs/examples/reasoning-replay/m471-2026-11-27/`. **Root cause:** the phase protocol was a measured confound; it does not explain every underlying model arithmetic error. **Alternatives considered:** train a router immediately, add a planner, rerun complete trajectories, silently fix old prose or treat the historical response as gold. **Decision:** archive the old phase source/scorer/tests and full dependencies in a verified external source snapshot; retain stable generic improvements. Reuse model-only ExecutionBackend, retained-context validation and inference profiling for four paired decisions. The default runtime SHA remains unchanged from the start of cleanup.

**Trade-offs:** independent replay isolates a decision and cannot prove the rest of a task would succeed. It needs complete retained input and trusted provenance; metadata-only history is insufficient. Token admission uses same-model historical measurements with a stated margin, then checks current reported counts; it is not exact engine-tokenizer accounting. **Verification:** eight actual local requests, one excluded warmup, alternating order, no generated tool/result execution, identical context fingerprints and model settings except thinking. All 244 historical M4.6.1 evidence/report files remained byte-identical. Stable empty/truncated tests moved into the normal regression suite rather than being lost with experimental tests.

**Actual result:** both modes chose the same correct tools/arguments and valid recorded-error retry in three cases. Thinking ON added no correctness there. Both final answers repeated the wrong North first-year formula (`82×24+50` labeled1034 instead of using12 payments). ON fixed the secondary “which offer is cheaper” contradiction but did not satisfy complete mathematical correctness. The four classifications are three “OFF sufficient” and one “neither sufficient,” not a production policy. The final input preserved earlier erroneous assistant prose; observed repetition is consistent with contamination from history, but that causal explanation has not been independently tested.

**Remaining limitations:** one sample per mode, four selected contexts, ambient memory/cache/order effects, one local model and no full workflow execution. Thinking OFF is temporary, not an intended permanent router policy. **Interview explanation:** “I removed the experimental controller as a confound and replayed exact recorded states against the same local model. Model-only replay lets me measure a decision without repeating tool side effects. A historical completion is evidence, not ground truth.”

**Potential follow-up questions:**

- **Why not label every tool stage OFF and final stage ON?** Three structured decisions needed no additional thinking, but the final decision still failed both modes. Four cases cannot support a stage-based production rule.
- **How did you prove isolation?** Paired model settings differ only in inference mode; exact message/tool fingerprints match, generated outputs are never appended to future requests, and the harness accepts schema data rather than executable functions.
- **How is the old work recoverable?** A verified local ZIP contains both complete source trees, original wheels, dependency versions, Git patches and hash manifests; historical reports/results remain in the active documentation tree unchanged.
- **What should a future planner-router evaluation measure?** Held-out frozen states, repeated quality/latency trade-offs, router/decomposition overhead and coverage/confidence, separately from executor errors. No router or additional LLM judge was added here.

## PlanCat: advisory planning without a second execution protocol (M4.8)

- **Problem:** Investigate upfront reasoning recommendations without the archived `finish_planning` protocol failure.
- **Observed behavior:** Initial Liquid outputs violated the requested JSON schema. One diagnostic wrote prose in `thinking`, nested checklist arrays, and an extra brace. A second prompt-only check still failed. Native JSON Schema requests yielded structurally valid outputs but invented missing bill details for a greeting and listed already-supplied calculation arguments as missing. See [retained artifacts](examples/plancat/) and [verification](plancat-verification.md).
- **Expected behavior:** A concise, schema-valid and relevant advisory decision, without tool execution or final-answer generation.
- **Root cause:** Schema nonconformance is observed. Why the model follows target-agent domain behavior instead of planner instructions is a hypothesis; there is no evidence that a larger reasoning budget would fix it. Schema constraints fix output shape, not relevance or grounding.
- **Alternatives:** Another phase-completion tool, interleaved replanning, a trained router, or prompt-only JSON. The first repeats the previous protocol problem; the next two are outside this milestone. Prompt-only generation remains available for generic backends, but it failed this Liquid smoke.
- **Decision:** One model-only preflight; optional documented LM Studio JSON Schema output through the existing LiteLLM connector; Pydantic validation; no planner retry. The user explicitly changed Adaptive failure fallback to ON. Explicit ON/OFF still wins, and cancellation stops the request.
- **Trade-offs:** Extra planner latency and model-switching overhead; a valid but poor plan can distract the executor. No routing quality guarantee is made. A fallback ON request can itself be expensive or unsupported.
- **Verification:** Scripted tests exercise one/zero planner calls, overrides, isolated request settings, failure/timeout, cancellation, recording privacy and Studio history; live UI traces preserve actual outputs. Total time includes planning, while planner tokens stay separate from executor aggregates.
- **Remaining limitations:** Small-model instruction following, advisory semantic grounding, context limits, server-side cancellation and hardware residency. No inferred checklist completion, semantic verifier, automatic escalation or replan was introduced.
- **Interview explanation:** “I kept planning outside the executor loop. The planner recommends a request-scoped policy and checklist, but the existing graph still validates and executes tools. Structured output made the result parseable; it did not make the plan correct, so we retained the bad outputs for manual evaluation.”
- **Follow-up:** Why not turn the checklist into graph state? It would accumulate stale guidance and risk becoming another mandatory execution protocol. Why ON fallback? An explicit product policy after planner failures, not a result established by the four-case replay study.

### Embedding-based adaptive reasoning routing: future research

**This is not implemented.** An alternative would embed the latest request plus a compact representation of relevant state: known constraints, available tool schemas, prior tool errors/results, remaining budget, and the pending decision. Historical paired ON/OFF evaluations could be retrieved as nearest neighbors. Those pairs must use identical input contexts, model/tool versions, sampling budgets and scoring criteria; different trajectories are not automatically pairs.

A small classifier could learn whether ON improves correctness enough to justify its extra latency. Its target is **reasoning benefit**, not merely task complexity: a long task may be mechanical, while a short question may require difficult constraint reasoning. Labels need independently assessed quality differences, latency, token cost, failure categories, and representative held-out tasks. Four exploratory cases are far too few. Missing or confounded labels should not be treated as reliable supervision.

A local embedder/classifier could avoid generative planner decoding and a second large resident model, reducing latency/memory. That is a hypothesis until measured. Semantic similarity alone cannot establish equivalent reasoning requirements: a changed fee, correction, dependency, tool error, or hard constraint can alter the right policy. Retrieval must track provenance and uncertainty rather than copy a neighbor's decision unconditionally.

| Alternative | Benefit | Cost / limitation |
|---|---|---|
| Upfront generative PlanCat | Interpretable checklist and flexible assessment | Extra generation and residency costs; hallucinated constraints |
| Step-level LLM routing | Can respond to errors or new tool evidence | More calls, overhead and routing/protocol failure opportunities |
| Embedding + classifier | Potentially low-latency fixed-size prediction | Needs representative paired labels; can fail out of distribution; no free-form checklist |

**Interview questions:**

- **How would you train this router?** Freeze paired contexts, obtain transparent quality and latency outcomes, define the benefit threshold, split by task/source to prevent leakage, and evaluate calibration plus total quality/latency—not classification accuracy alone.
- **Why not nearest-neighbor similarity alone?** Similar wording can hide different constraints and missing facts. Similarity is evidence retrieval, not proof that thinking helps.
- **When would you reconsider upfront routing?** After manual PlanCat testing and a larger, controlled paired dataset demonstrate whether its recommendations add value relative to planner overhead. No production policy follows from the preliminary replay cases.

### Subsequent Qwen planner default verification

NegoCat now selects the same installed Qwen model ID for planning and execution. The planner
explicitly requests thinking OFF even when its recommendation turns executor thinking ON.
Two real requests produced valid native-schema plans: the greeting had an empty checklist and
recommended OFF; a constrained three-offer negotiation produced six checklist steps and recommended
ON. The executor correctly excluded a 24-month offer, selected eligible offer B at $960 first-year
cost, and computed $540 annual hypothetical savings. This is two smoke cases, not general routing
validation. Exact outputs and evidence are in [the Qwen report](qwen-planner-verification.md).

Planner latency was 28.363 s for the greeting (58 output tokens) and 14.589 s for negotiation
(305 output tokens); end-to-end execution was 32.425 s and 97.374 s. Both planner requests reported
zero reasoning tokens. Qwen was already shown as loaded before the greeting. We have not measured
server-side scheduling/schema compilation/prefill breakdowns, so a cold-load explanation for the
first latency would be unsupported. No latency optimization was introduced.

One Qwen loaded instance with the same ID was observed before and after both executions. Separate
Python connector clients are not separate loaded weight instances; both addressed the same server
model key. No explicit model loading, unloading, duplication or residency commands were issued.
Consumer-supplied planner presets keep model-specific thinking options out of the generic UI:
switching to Liquid clears OFF; switching to Qwen restores OFF.

**Interview follow-up:** Does using the same model imply the planner and executor share reasoning
settings? No. Each HTTP request has independent parameters. The captured planner requests used
`reasoning_effort=none`; complex executor calls used `high` against the same model ID. A valid
recommendation remains advisory, and explicit user overrides plus failure-ON policy remain intact.

## M4.8.1: reasoning benefit is not planning necessity

- **Problem:** Liquid's detailed plans were unreliable and Qwen planning added overhead. The initial
  planning-skipping router request was superseded before live execution by a reasoning-only router.
- **Decision:** Keep binary classification, advisory planning and actual execution separate. The router
  returns only `requires_thinking`; it cannot produce a plan or trigger tools. Explicit ON/OFF avoids
  an unnecessary router call. PlanCat remains an independent opt-in, disabled by default in NegoCat.
- **Observed behavior:** Liquid returned true for the greeting, simple savings calculation, complex
  negotiation and follow-up correction. All outputs were schema-valid, but the simple-case decisions
  unnecessarily selected ON under the supplied behavioral guidelines. Exact evidence is in the
  [report](reasoning-router-verification.md); failures were not retried or silently corrected.
- **Measurements:** Routed greeting 34.842 s versus direct OFF 2.521 s; routed calculation 12.627 s
  versus direct OFF 4.737 s. Router call overhead was 4.294 s and 1.522 s. These are one sample each,
  with controls later in the run and uncontrolled warm state; the differences do not isolate router
  overhead, inference caching, scheduling, reasoning or model switching.
- **Trade-off:** A nine-token binary response can still add substantial latency and another resident
  model. Accurate output syntax is not a classifier-quality guarantee. The observed default did not
  reduce simple-request latency; it is retained as requested for manual evaluation, not promoted as
  a proven optimization.
- **Verification:** Tests cover false/true, strict validation, no retries, failure-ON, override bypass,
  independent optional planning, fixed thinking across tool rounds, cancellation, concurrent requests,
  full/metadata/off recording, restart recovery and read-only historical UI. The existing profiler
  forwards native structured-output capabilities so composition does not weaken schema enforcement.
- **Root cause:** Classification errors are observed. Why Liquid preferred true in every case is
  unproven; prompt bias, model capability and inference behavior are hypotheses, not established causes.
- **Remaining limitations:** Tiny development smoke set, growing context costs, best-effort redaction,
  unknown provider timing breakdowns and server-side cancellation. No trained classifier, automatic
  escalation/replanning, embedding routing or pipelined execution has been added.
- **Interview explanation:** “A router predicts whether extra reasoning is worth its cost. A planner
  proposes advisory steps; the existing graph executes registered tools. I preserved these boundaries,
  measured the extra router call, and found that valid binary outputs still made poor simple-case
  decisions. The new feature worked architecturally but did not demonstrate a latency win.”
- **Follow-up question:** Why not pipeline PlanCat and execution? That changes context ordering,
  cancellation, provenance and the guarantee that the executor sees a validated plan. It is documented
  as a possible future optimization, not silently introduced during this milestone.

## M4.8.2: sequence classification changes the inference boundary, not the need for evidence

- **Milestone:** M4.8.2, after the Liquid generative router returned ON for all four M4.8.1 smoke cases.
- **Problem:** Avoid paying autoregressive routing/reasoning overhead for simple requests without
  hardcoding domain-specific rules or changing the executor loop.
- **Observed behavior:** The pretrained Qwen3 classification head selected OFF for greetings and
  savings; 11/12 provisional routing expectations matched, versus Liquid's 4/12. It missed a dependent
  cost/eligibility case. A long correction selected OFF and still produced correct arithmetic, with
  overly absolute negotiation advice. Cold classifier initialization exceeded ten seconds; a long
  context routing call took 5.876 seconds despite short warm examples taking roughly 48–152ms.
- **Expected behavior:** A reusable decision component should distinguish where thinking helps,
  stay off the event loop and avoid claiming a calibrated correctness guarantee.
- **Evidence:** [Complete report](classifier-router-verification.md),
  [fixed cases and exact scores](examples/classifier-router/routing-results-v1.json),
  [actual execution records](examples/classifier-router/smoke-v1/summary.json),
  [classifier implementation](../yourmeow/planning/classifier.py),
  [focused tests](../tests/test_classifier_router.py).
- **Root cause:** Confirmed: the checkpoint has a sequence-classification head, not a causal LM;
  generative chat completion is the wrong inference interface. Published training excludes multi-turn
  routing. Why a particular score is wrong and how much memory pressure contributes to latency are
  unresolved; host swap was substantial, but no causal memory experiment was performed.
- **Alternatives considered:** Further Liquid prompt engineering; treat the checkpoint as generative;
  train a new router; MPS-only deployment; force a confidence threshold. None was justified here.
- **Decision:** Native Transformers forward, local safetensors and remote code disabled; lazy shared
  CPU model behind the common Router protocol, one worker, one per-request decision. No threshold.
  Keep Liquid selectable; promote the classifier only as a provisional development default with
  limitations exposed. Preserve explicit overrides, PlanCat independence and conservative ON failure.
- **Trade-offs:** Less warm routing overhead and more selective decisions on this set, in exchange
  for new optional dependencies, about 2 GiB RSS in probes, cold initialization, serialized queueing
  and out-of-domain contextual classification. No extra reasoning or tools are generated by routing.
- **Verification:** Native CPU/MPS probes; twelve fixed cases, two context formats; four adaptive
  execution turns plus matched greeting/calculation ON/OFF controls; fake-loader unit tests, framework
  regressions on Python 3.11/3.13, frontend/browser checks and read-only historical screenshots.
- **Remaining limitations:** Scores are uncalibrated. Latest-only and context formatting can change
  routing; truncating old messages may discard facts. CPU cancellation cannot kill a running native
  forward. Native inference was verified on Python 3.13, not separately on 3.11. No broad thinking-
  benefit ground truth, deployment threshold, causal residency benefit or voice latency guarantee.
- **Interview explanation:** “I separated binary routing from generation, verified the checkpoint's
  actual architecture and labels, and reused one CPU classifier across requests. It improved our
  small routing check, but I measured cold startup and retained false predictions rather than
  presenting softmax scores or completed agent runs as proof of correctness.”
- **Potential follow-up questions:** Why CPU? Two MPS probes were slower and the executor already uses
  Metal; it is a measured provisional choice. Why not threshold .8? Post-hoc matches fell from 11/12
  to 5/12 by over-selecting ON. Why not just classify complexity? A complex correction succeeded OFF;
  usefulness of reasoning needs paired task outcomes. How is reuse safe? One service owns one model,
  a worker serializes access/replacement, and request-local traces/configs stay separate. Why no
  automatic download? Model acquisition/license/code review is explicit; serving is local-cache-only.

This is a historical observation, not a replacement for earlier generative-router evidence. Future
router work should use paired identical-context ON/OFF executor outcomes and separate initialization,
context growth and host memory effects before training or tuning a policy. Streaming/pipelined planning,
voice, batching, caching and speculative decoding remain unimplemented here.

## Arch-Router: engine ownership matters when choosing a routing model

- **Milestone:** Follow-up to M4.8.2, requested by the user after inspecting the CPU implementation.
- **Problem:** The sequence classifier ran outside LM Studio. The user wanted routing to use the same
  local serving infrastructure rather than a second Python model lifecycle.
- **Observed behavior:** The CPU classifier worked structurally but required roughly 2 GiB RSS in
  probes and substantial cold initialization. Arch-Router, served as GGUF by LM Studio, selected OFF
  for simple cases and ON for dependent constraints. It matched 11/12 provisional judgments, with
  an unnecessary ON for an ambiguous help request. A warm adaptive greeting took 4.295s including
  .678s routing; the first executor request was much slower despite short routing latency.
- **Expected behavior:** Keep the orchestration generic while delegating inference-engine ownership
  to the user's chosen server; measure total latency rather than assuming an engine switch is faster.
- **Evidence:** [Full report](arch-router-verification.md), [raw routing](examples/arch-router/routing-v1/results.json),
  [actual executions](examples/arch-router/smoke-v1/summary.json),
  [warm greeting](examples/arch-router/warm-greeting-v1/summary.json),
  [router implementation](../yourmeow/planning/router.py), [tests](../tests/test_named_router.py).
- **Root cause:** The earlier model choice used a classification head needing a separate inference
  interface. That was technically viable but did not match the user's preferred serving boundary.
  Exact causes of Qwen's initial 24.846s invocation were not isolated; its loaded-state snapshots do
  not prove cold weight loading, and routing accounted for only .474s of that request.
- **Alternatives considered:** Retain Torch CPU/MPS serving, convert the classification head without
  verified LM Studio support, continue Liquid-only routing, or use a routing-trained causal LM.
- **Decision:** Remove the active classifier/dependency/control path, preserve its evidence and a
  recoverable code archive, and use Arch-Router's configurable named-route pattern through existing
  LiteLLM. Normalize the result into the same request-local boolean; retain the existing graph.
- **Trade-offs:** One serving stack and no Python router weight allocation, in exchange for a small
  autoregressive routing request, model residency/memory considerations and a routing task that is
  adapted to thinking benefit rather than specifically trained for Qwen ON/OFF outcomes.
- **Verification:** Twelve fixed model-only cases; four adaptive executions, two direct OFF controls
  with identical first executor inputs, a separate warm greeting, strict schema/privacy/override
  tests, framework regressions, actual browser tools/context/error checks and historical inspection.
- **Remaining limitations:** Unvalidated thinking-benefit generalization, unnecessary ON for ambiguity,
  no controlled long-task ON/OFF quality experiment, variable executor latency and server cancellation
  uncertainty. LM Studio-reported flags do not by themselves prove an acceleration speedup.
- **Interview explanation:** “I revised the inference boundary to match our deployment environment.
  Instead of keeping a separate Torch classifier, we serve a routing-trained generative model through
  LM Studio and normalize its named routes at the existing backend boundary. I preserved the previous
  results and measured routing separately from total response latency.”
- **Potential follow-up questions:** Why preserve old metadata? Historical records must remain readable
  without keeping executable code. Why allow `other`? It records an unmatched route and falls back ON
  rather than pretending a valid recommendation. Why not declare 11/12 accuracy? The expected labels
  are provisional judgments, not measured reasoning-benefit ground truth. Why not use the router's
  checklist? It has none; planning remains an optional independent component. What next? Compare
  identical executor states under ON/OFF before learning or tuning a benefit policy.

This supersedes the classifier as an active development default, not its historical measurements.
The current integration adds no new cache, speculative decoding, batching, trained policy or voice work.


## Retiring the Liquid-era routing protocol

- **Problem / milestone:** After adopting Arch-Router, the previous Liquid-oriented boolean prompt
  and its verification CLI remained active alongside named routes.
- **Observed behavior:** Code inspection found two executable output contracts despite Arch being
  the selected default; this was redundant maintenance, not a new live-model failure.
- **Decision and alternatives:** Remove the old prompt/branch and Boolean settings option rather
  than retain a compatibility execution mode. Normalize named output into the same internal boolean
  decision. Keep the historical trace parser and archived source/results, and leave independent
  Liquid PlanCat support unchanged. No model-name blocklist was added to the generic backend.
- **Trade-off:** Existing clients explicitly requesting `route_format="boolean"` must migrate;
  historical executions can still be inspected without retaining their old inference path.
- **Verification / limitations:** Tests reject retired active configurations, accept old trace
  metadata and preserve named-route failure, override, cancellation, recording and browser flows.
  This cleanup does not change Arch's decision quality or fix semantic grounding.
- **Interview explanation:** “I separated data compatibility from executable compatibility: old
  records remain readable, but redundant inference code and UI choices are retired.”


## M4.8.3 — Speaking to a representative does not guarantee reliable offer tracking

- **Milestone:** M4.8.3, Negotiator Mode / manual call simulation.
- **Problem:** Advisor-style answers are unsuitable for a simulated service-provider call. We also
  need private customer limits, representative statements and customer approval to stay separate.
- **Observed behavior:** In the five-statement live fixture, Qwen spoke directly, but omitted the
  tracking tool on the $75 and $68 offers. It invented “loyal customer” history on turn 2. Turns 3
  and 5 repeatedly proposed invalid tracking arguments and reached execution limits. No customer
  approval was reached. This is an observed failure, not a hypothetical risk.
- **Expected behavior:** Record exact known offers, ask about unknown terms, reject hard-limit
  violations and refer a complete eligible offer for customer review without accepting it.
- **Evidence:** [Preserved transcript and requests](examples/negotiator/live-v1/),
  [later-turn continuation](examples/negotiator/live-v1-continuation/),
  [verification report](m483-verification.md), NegoCat `tests/test_negotiation.py` and
  `tests/test_negotiation_studio.py`.
- **Root cause:** Confirmed normalized requests used quoted `"null"` / `"None"` instead of JSON null
  and confused a representative source-turn UUID with a superseded-offer UUID. Validation rejected
  those requests. The precise causal contribution of prompt length, tool design and model capability
  is not established. Source correlation does not establish semantic extraction correctness.
- **Alternatives considered:** Parsing representative sentences with regex, silently fixing tool
  arguments, adding an extraction LLM, or a second negotiation runtime. These could conceal model
  failures or add inference and orchestration complexity; none was introduced.
- **Decision:** A consumer-owned typed state and trusted offer-assessment tools run through the
  existing graph. Private price limits stay out of the prompt by default. Only explicit customer
  controls can change lifecycle/approval. A generic Studio interaction adapter transports setup and
  views; it owns no negotiation rules. Model speech remains advisory text, not an account action.
- **Trade-offs:** This keeps one runtime and deterministic approval checks, but tools still depend
  on model selection and correctly grounded arguments. Categorical eligibility can reveal whether
  a proposed price is acceptable; it does not mathematically hide all information about limits.
- **Verification:** Deterministic five-turn graph and actual WebSocket tests exercise the approval
  path and $28/$336 savings; privacy, cancellation, source IDs, constraints and restoration have
  focused tests. Actual live runs remain failures where observed. See the report for exact results.
- **Remaining limitations:** Prompting does not enforce truthfulness in speech. Snapshot persistence
  occurs at turn finalization; a crash can retain partial traces and older private state. No real
  agreements or account actions are available. Full recordings contain private brief data for the
  trusted local user, not for a public representative portal.
- **Interview explanation:** “I separated who supplies constraints from who supplies offers. The
  model can propose terms, but a deterministic domain function checks recorded terms before customer
  review. I preserved real failures instead of treating a completed model call as successful negotiation.”
- **Potential follow-up questions:** Why not put the maximum in the system prompt? Withholding it
  avoids accidental direct disclosure, while trusted closures can assess eligibility. Does that solve
  prompt injection? No; role envelopes and unavailable action tools constrain authority, but model
  prose can still be manipulated. Why generic metadata rather than new SQL tables? The current
  consumer snapshot is bounded interaction state and reuses existing policy/lifecycle; normalized
  domain storage may become useful if offer-level querying is later required.


## M4.8.4 — Structural guarantees, repair loops and cache evidence

**Milestone:** M4.8.4. **Problem:** Native tool arguments could pass through the provider as strings such as `"None"`, despite numeric/null schemas. **Observed behavior:** Two generic native probes failed nullable validation; no invalid tool ran. Structured OFF produced valid nullable, numeric, array and enum arguments. Structured ON also produced empty outputs; all five structured-OFF negotiation turns completed but never requested customer approval. **Expected behavior:** Valid arguments and a grounded, complete task outcome.

**Evidence:** [Task 1](m484-task1.md), [Task 2](m484-task2.md), [live artifacts](examples/constrained-tools/), [cache evidence](m484-task3.md). **Root cause:** Native argument validation was post-generation; semantic tool selection remains a model limitation. The precise cause of the empty thinking-ON output is unresolved. **Alternatives:** Coercion or repeated repair calls would obscure errors and risk loops. **Decision:** Block invalid tools for the current request; optionally constrain the entire action grammar, preserving the existing executor. **Trade-off:** Structured streaming buffers actions until complete; grammar correctness does not establish user intent or arithmetic correctness. **Verification:** Deterministic tests and actual local Qwen requests; failures retained without retries. **Remaining limitations:** Thinking-ON compatibility, missing offer tracking/approval and unsupported advanced schema features.

**Cache decision:** Reuse engine-owned prefix caching. Server logs reported 3,840 cached tokens on repeated structured prefixes, versus zero on changed-prefix controls. Client TTFT fell from 4.853s to 0.449s in one controlled pair. This is an observation, not a population speedup estimate. The installed integration creates a fresh schema compiler per request but caches tokenizer vocabulary; internal compiler caching and isolated compilation cost remain unknown. **Trade-off:** Provider cache lifetime is independent of application recording/deletion policy.

**Interview explanation:** A schema can guarantee the shape of an action without guaranteeing that the action is appropriate. We separated generation constraints, strict execution validation and task success, then measured cache reuse through explicit engine counters. **Follow-up:** Does faster generation prove a cache hit? No; engine hit/miss counters provide stronger evidence. Can replay repeat a tool? Historical inspection remains read-only. Can grammar fix hallucinated prices? No, valid numbers can still be unsupported.


### M4.8.4 follow-up — rejected completion debug visibility

Observed: a user reproduced invalid_structured_action with thinking OFF. The live card showed completed because the provider returned a response, although the action validator rejected it. Missing recording content made empty versus malformed output impossible to distinguish. The cause of this particular rejection remains unknown. Decision: render the rejected action as failed without rewriting persisted provider lifecycle records; explain how to start a Full-recording reproduction and avoid equating absent retained data with an empty provider response. Verification:60 frontend tests passed, including live and historical rejection regressions; production build passed. Historical content not retained cannot be recovered.


### Experimental engine-level thinking-aware constraints (pending live verification)

A reversible local MLX engine patch delays the final JSON grammar until the actual prompt's open thinking section closes, using the dependency's existing ThinkingAwareLogitsProcessor. Eight offline tokenizer/processor tests passed, including the original recorded action schema. This does not yet establish LM Studio HTTP compatibility; the running engine must be reloaded before live verification. No reasoning-channel action extraction is used. Backup, patch, tests and rollback are under `~/.yourmeow/engine-patches/m484-thinking-aware-20261128/`. Runtime updates can overwrite this experimental patch; no official upstream release is claimed.


#### Live patch attempt outcome — preserve unsuccessful evidence

After an authorized LM Studio restart, OFF returned a valid final structured action in4.281s; ON timed out at60s. An explicitly announced180s streaming follow-up ended after164.192s with all4096 completion tokens reported as reasoning, no final content and finish_reason=length. No tools executed. Source/pyc hash checks found that the engine package reverted to original bytes during model loading, so the active patched implementation could not be established conclusively. This attempt does not verify the engine fix. The original engine was retained and a clean restart performed; patch/tests/rollback remain archived for reproducible developer-runtime work. The engine activation boundary and reasoning-budget exhaustion are separate issues. No automatic extraction or execution of reasoning-channel content was introduced.


### MLX Serve smoke test — reasoning support is not full schema support

Observed with26.11.4 and the existing Qwen9B weights: ON correctly deferred the grammar until the reasoning boundary and returned final-channel JSON in54.878s, but max_monthly_bill=null violated our schema. OFF returned structurally valid JSON in20.096s while assuming the current bill was the user's budget. Pinned grammar source relaxes root anyOf to any JSON, confirming that parsed union schemas are not fully enforced. No tools executed and no backend migration was made. Separate engine capability checks must cover phase boundaries, schema expressiveness and semantic task quality. [Actual requests, results and source evidence](mlxserve-verification.md). Two cold/warm samples are not a speed benchmark.


### JSON envelope v2 — determinism at the execution boundary

Decision: replace unsupported wire-level union enforcement with a simple constrained envelope and exact local per-tool validation of the complete batch. No valid sibling executes if another call is invalid. The old reference-relocation compiler was removed; historic recorded schemas remain immutable. This separates syntactic JSON, schema validity and semantic grounding. Actual MLX Serve savings runs returned25/month and300/year in8.114s OFF and19.443s with Adaptive ON fallback. The router's MLX Serve directory load failed; the default therefore preserves LM Studio for Arch-Router. The original offer prompt exhausted4096 reasoning tokens in162.601s with no final action, preserved as failure. Deterministic tests cover strict batch rejection and old context compatibility; this does not fix model intelligence. [Report](structured-envelope-verification.md).


### Provisional response streaming without partial tool execution

Observed: a cancelled Negotiator turn looked like a blank failure because structured JSON was withheld until completion. A later run succeeded; cancellation origin was not established. Decision: decode only recognized respond/content prefixes into a labelled draft, retaining strict full-action validation and ordinary runtime finalization. Never expose reasoning or execute partial tool proposals. Final output replaces drafts; failure/cancel/disconnect removes them. Live controlled OFF greeting:66 deltas,first text3.759s,completion6.433s,exact draft/final equality. ON still delays visible text until thinking ends; it was not disabled as a workaround. [Verification](streaming-verification.md).


### Schema-backed JSON setup for manual simulation

For testing convenience, generic Studio controls now accept a JSON object as an alternative to the
schema-driven form. NegoCat supplies its own safe template and selects JSON by default; no negotiation
field names were added to the framework. Local syntax checks do not replace backend validation.
Null/zero distinctions and explicit permission defaults remain intact. Frontend64 tests, NegoCat45,
framework350 with1 skipped, and3 setup browser checks passed. This is a setup UX change, not an
inference or authorization change.


### Structured tool actions may contain provisional assistant text

Observed in exported run `f08eb745-4770-4d5b-a0d5-a89e609a6709`: the model returned a
`tool_calls` action with both calls and nonempty content, finishing with `stop`. The wire schema
allowed this combination, but the adapter rejected it as `invalid_tool_action` before execution.
This was a schema/adapter contract mismatch, not evidence of failed grammar activation or truncation.
The adapter now preserves text alongside validated calls using the existing normalized assistant
contract. The existing graph executes the tools and continues; this text is not a final response.
Whole-batch argument validation remains mandatory, including when accompanying text is present.
Regression coverage exercises streaming/non-streaming, both thinking settings, and rejection of an
invalid second call before any normalized calls are returned. No inference retry or coercion was added.

### Customer approval must close the representative-facing simulation

Previously, NegoCat approval only marked private state completed; it did not tell the
representative the customer had approved. The consumer now validates the reviewed offer,
records an exact-term, simulation-only confirmation, and then completes the session.
The framework transports consumer-supplied public interaction messages and action payloads;
it contains no negotiation policy. A deterministic confirmation avoids another model call
altering approved terms. Full-recording metadata preserves the confirmation on restoration;
recording restrictions still apply. No binding agreement or external action occurs.

### Targets, confirmed-offer savings, and visible execution steps

Observed run `e2a3644c-ce13-499c-a2e3-765d5c809189` recorded an eligible offer, then
requested savings for the aspirational target rather than that offer; a third invocation
was cancelled. Intermediate text was easy to mistake for an already completed answer.
NegoCat guidance now separates goals from hard limits, allows near-target eligible offers
to reach customer review, and distinguishes hypothetical from confirmed savings.
Offer-recording results supply actual-price recurring savings when current-bill disclosure
is authorized, avoiding an unnecessary repeated calculation without revealing private data.
This does not deterministically enforce semantic grounding or guarantee fewer model calls.
Studio labels text accompanying tool requests as intermediate and renders observed routing,
planning, model and tool steps. Its live timer measures time since the status display mounted;
recorded run metrics remain the source of total request duration. No hidden reasoning is shown.

### Representative confirmation is not customer approval

Observed run `459a331c-f298-45f2-9d4c-575efbc2fc15` recorded a complete eligible offer
with `confirmed=false`, then repeated an approval recommendation after generic `tool_failure`.
Eligibility and representative confirmation are separate gates. The consumer's model-facing
field is now `representative_confirmed`; persisted `confirmed` remains compatible. The consumer
returns actionable domain rejection codes, with unchanged rejected recommendations blocked
before repeating the recommendation operation. Corrected facts require a superseding record.
A completed tool transport can contain a rejected domain result (`success=false`); callers must
inspect that result. These protections do not guarantee semantic confirmation or useful recovery.
No generic runtime, approval gate, historical record, or database schema was weakened or rewritten.

### Simulation persona is independent of authorization

At user request, NegoCat's text simulation now speaks as the customer in first person,
using selective Voss-inspired empathy, tentative labeling, mirroring and calibrated questions.
This is a consumer prompt change, not a framework identity or permission change. Private approval,
constraint checks, disclosure restrictions and simulation-only acceptance remain enforced as before.
Advisor Mode and historical transcripts are unchanged. Deterministic tests verify prompt wiring
and approval wording; they do not establish live negotiation quality or tactic effectiveness.

### Router provider failure need not force executor thinking

NegoCat now configures a secondary model on its already-running MLX Serve endpoint when
Arch-Router on LM Studio fails. The generic router attempts each explicitly configured model
once, sequentially; a valid primary decision ends the chain. Invalid output, timeout or provider
failure advances to the next model. Cancellation propagates without trying a secondary model.
If all fail, the existing adaptive thinking-ON fallback remains. Explicit executor overrides
still bypass routing. Per-attempt safe metadata is retained in existing traces, without nested
copies of prompts or outputs. Each attempt has the configured timeout and remains within the
outer execution deadline. This adds latency when the primary is unavailable; it is not a claim
of improved routing quality. A single live greeting used Qwen thinking OFF after unavailable
Arch-Router: 0.671s secondary latency, 0.994s chain, 270 input/6 output tokens, thinking_off.

The Qwen-secondary-router default above was subsequently withdrawn at user request.
NegoCat again uses Arch-Router only, with direct thinking-ON fallback on failure.
Generic opt-in fallback configuration and historical test evidence remain available;
Qwen is no longer implicitly invoked as a secondary router.

### A nullable argument can be structurally valid and factually wrong

Run `4f03e5a2-12ac-42ce-9515-ea6cf06a0e44` supplied no upfront fees, but the model recorded
`upfront_fee=null`. The tool correctly returned missing_upfront_fee; the model then asked for
information already supplied and mentioned internal system state. NegoCat now describes explicit
fee waivers as zero directly in the tool argument schema, instructs source-aware record correction,
and discourages internal bookkeeping in speech. No automatic coercion or parser was introduced.
Deterministic tests cover unknown versus zero, superseding correction with the same source ID,
and successful customer-review referral without customer acceptance. Live adherence is unverified.

### Same-settings retry for empty budget exhaustion

Run `5860b4cf-7e80-4012-a01f-a091fb97b38e` reported 4096 output tokens, all reasoning,
empty final output and finish_reason=stop. At user request, NegoCat enables one model retry
for empty, budget-exhausted completions, retaining thinking mode and exact inputs. Generic
runtime default remains disabled. Retry has its own invocation record and explicit event;
previous tool results remain immutable context, not actions to replay. It consumes the original
execution deadline and invocation allowance. Same settings can reproduce the same failure;
this trades extra latency for a chance of recovery without silently changing reasoning policy.
Deterministic tests verify stream/nonstream behavior, ON/OFF preservation, bounded retries,
malformed-output exclusion and no duplicate tool execution. No live reliability gain is claimed.

### Opaque source identifiers should be resolved by the application

Run `deb41ac4-b33e-43f4-9ae3-d57080d5c6ae` supplied representative source UUID
`b18ca50f-45fc-47f3-b55e-6a911c532240`; the model omitted `45fc` when copying it.
The source check correctly rejected the call, but generic tool_failure led to confused speech.
NegoCat's model interface now uses current or turn:N source references resolved from actual
session statements. Internal UUIDs and historical provenance are preserved, not guessed or
fuzzily repaired. Explicit validation rejects cross-session/unknown references. Recording errors
return safe actionable domain results. This removes a clerical copying task, not semantic grounding:
the model can still misread terms or select the wrong valid historical source.

Three live source-reference simulations subsequently reached simulated approval. The correction
case exposed UUID copying failure in supersedes too; final code adds offer:N resolution rather
than treating source identifiers as an isolated special case. A separate observed “Then wait”
utterance motivated separating representative_message from internal control instructions.
These additional fixes are unit-tested, not claimed as live-verified by the preceding runs.
See [the full report](negotiator-source-reference-report.md) for actual traces and limitations.

### Timeout selection needs complete dialogue measurements

Three six-turn streaming scenarios were attempted with unchanged thinking-ON fallback and current
4096-token budget, using existing inference profiling and memory sampling. Each stopped at the
fifth, above-budget/no-fee offer: 12 turns completed, 3 hit the 300s execution deadline. The 21
completed model calls took 7.38–32.48s; three calls exhausted 4096 reasoning tokens after about
166s and their same-settings retries were interrupted by the outer deadline. No identifier or tool
validation error caused these waits. A provisional 60s total per-invocation deadline would retain
all observed completed calls, but was not implemented or tested as a policy. Three related examples
cannot establish an optimal threshold or prove retry benefit. The planned final offers were not run.
See [the report](negotiator-timeout-benchmark-report.md) for raw profiles, failed attempts, resource
observations, semantic errors and counterfactual timeout comparisons. No prompts were changed to
improve benchmark results. Completed execution remains distinct from correct negotiation.

### Distinguish decode work from orchestration overhead before optimizing

Deep inspection of the three long-dialogue failures found one successful recording call, one
4096-token reasoning exhaustion and one unchanged retry per timed-out turn. Engine logs show
roughly 25–26 generated tokens/sec and grammar deferral without a reasoning-boundary transition
on the failed calls. Tool writes were sub-millisecond; there was no tool loop or planner overhead.
Double-encoded tool JSON and duplicated offer history are confirmed interface burdens, but their
causal role in prolonged reasoning remains unproven. Do not blame them solely on correlation or
promote provisional speech as a shortcut. See [deep analysis](negotiator-timeout-deep-analysis.md).

### Total invocation deadlines are separate from socket and whole-turn timeouts

The framework now offers an opt-in total backend-invocation deadline that includes streaming.
NegoCat provisionally chooses 90s, while generic defaults stay disabled. Timeout and empty-budget
recovery share one retry allowance; mode/settings/context are unchanged. There must be time for a
full configured attempt within the original deadline. Failed attempts have their own model_failed
record, no fabricated assistant output/usage, and remain visible even if recovery succeeds.
Cancellation is never a retry trigger. The timer bounds waiting, not model correctness.

New model-facing offer feedback separates recording success from eligibility and supplies explicit
known-cost comparisons. New tool results are JSON objects instead of nested escaped JSON strings;
compact state references preserve full underlying audit records. These changes are evaluated as a
bundle, not claimed as a causal ablation. Historical inputs and Preference Lab records are not rewritten.

Fresh bundled-change verification completed 18 turns and 33 calls across three negotiations, all
reaching simulated approval with correct recorded savings. Individual-call mean was 20.20s and
maximum 33.79s; whole-turn maximum was 69.63s across multiple calls. No live timeout/retry fired;
90s remains a provisional margin, with timer behavior tested deterministically. The formerly failed
post-tool calls completed in 17–20s despite near-identical or slightly larger input token counts.
This supports investigating representation clarity, not claiming a causal prompt-compression win.
Unsupported tenure claims and flexible-contract wording remain model failures. See
[the implementation and verification report](negotiator-reliability-improvements-report.md).

## CacheCat and conversational acknowledgments — November 29, 2026

**Problem:** Negotiator turns can leave a representative waiting through several model calls.
A fast acknowledgment and a reusable answer solve different parts of this problem.

**Decision:** Keep CacheCat application-owned and optional; NegoCat owns neutral seed replies and
eligibility. Serve only exact reviewed replies initially. Embed and retrieve in shadow mode.
Expose an optional model-only JudgeCat and explicit idle verification drain; do not run a judge
automatically on the same constrained GPU as the foreground executor. No semantic offer decisions
are reused. Emit a literal acknowledgment as a separate delivered utterance, never a fake model token.

**Observed failures:** A first event-relay prototype created a new task for each generator resume.
The new deadline regression test showed that the original timeout could expire on a finished task
instead of stopping inference. Keeping the generator in one producer task restored deadline behavior.
A new browser test initially leaked a saved fixture session, breaking a later test that assumed one
session; adding source-session cleanup fixed test isolation. These were implementation/test issues,
not model failures.

**Engine compatibility:** The installed MLX Serve 26.11.4 rejects Nomic Q8_0 embedding GGUF files
explicitly. Selecting a quantization without verifying endpoint/architecture support was insufficient.
Native BGE-small MLX loaded successfully after `/v1/models/rescan`; a pre-rescan request returned
503. Its source selects BGE CLS pooling by checkpoint family when the converted checkpoint omits
sentence-transformers pooling metadata. An Arch-Router test on MLX Serve failed by treating the
`.gguf`-suffixed directory as a model file; the consumer router remains on LM Studio at user request.
No engine code or persistent settings were changed. Failures are preserved in the report artifacts.

**Trade-offs:** Conservative exact matching has low coverage; shadow matching does not speed a miss.
Similarity is not evidence that offer terms, permissions or current state match. SQLite is authoritative;
Qdrant is a rebuildable index. Dedicated cache-write permission is separate from recording consent.
A delivered filler phrase improves responsiveness without reducing final-answer time.

**Verification and limitations:** See [the report](cachecat-implementation-report.md) for actual
suite counts, embedding observations and screenshots. Judge correctness, useful cache coverage,
embedding precision and end-to-end latency benefits still require evaluation before semantic serving.
No model-generated answer is automatically labeled correct merely because a run completed.

**Interview explanation:** “I separated perceived responsiveness from model latency. We added a
recorded acknowledgment event and an optional reviewed reply cache. The cache validates state scope
and authoritative review/deletion data after vector search. A judge can approve future reuse off-path,
but it never blocks the current reply or executes tools.”

**Follow-up:** Why not cache every offer reply? Similar prices can have different fees, contract lengths
or approval permissions. Why not judge every hit live? It adds model latency and competes for local GPU
memory. Why a separate deletion hook? Derived data must disappear when the source is deleted, even if
an asynchronous judge finishes later. When to reconsider? After shadow-data review establishes safe
reuse coverage and measured resource costs; real-time voice must track time-to-ack separately.

## Contextual filler without another LLM call

**Problem:** Repeating “Hmm, let me think for a moment” on every slow turn sounds mechanical and is
particularly inappropriate after the representative asks to hold. Generating filler with another LLM
would add latency and compete with the executor.

**Decision:** Use the existing BGE embedder to select a short, authored NegoCat phrase or suppress
filler. Keep the framework selector generic; all negotiation examples and wording live in NegoCat's
data catalog. Classify only the latest representative statement; conversation turn position varies
wording. No private brief or tool schemas go to the embedder. A short pre-executor timeout falls back
to a neutral phrase. Cached replies skip selection. Selection and delivery are separately recorded.

**Observed limitation:** The first ten-input wording check classified “Thank you” as a greeting.
Adding a courtesy/suppression category addresses that behavior; the original observation is retained.
These examples include development exemplars, so they do not establish general classification quality.
In the first live simulation, the main executor still invented customer tenure and described a higher
first-year-cost offer as “better.” These are separate semantic failures, not acknowledgment failures.

**Trade-offs:** An extra embedding request adds a few milliseconds when warm and can queue on a busy
shared server; no new generative call is added. Similarity thresholds select harmless filler only.
Avoid promoting them into financial decision controls. Without an embedder, neutral rotation improves
variety but cannot claim semantic understanding. Future voice must avoid overlap between filler and
the substantive response, with separate delivery/latency accounting.

**Verification:** Focused tests cover semantic selection/suppression, ambiguity, timeout fallback,
concurrent request isolation and cancellation. Full recordings and measured results are linked from
[the report](contextual-acknowledgements-report.md). No new negotiation prompts, inference engine
settings or reasoning policies were tuned to the simulations.

**Interview explanation:** “I used embeddings to choose from approved conversational fillers instead
of adding an LLM call. Selection runs before the executor, so it cannot wait behind generation on the
same local server. The decision is request-scoped, deadline-bounded, and cannot change tools or
financial state. We record prepared and delivered events separately so filler is not mistaken for
model TTFT or successful task completion.”

## Reviewed hold fast path: similarity cannot prove a message contains no new information

**Problem:** A pure provider hold request unnecessarily reached the executor. The initial idea was
high-confidence BGE classification followed by an immediate reply. But “pure hold” also requires
establishing that no new terms, correction, question or action is present.

**Evidence:** In the local BGE check, `Please wait a moment while I check?` scored0.9597 against the
reviewed declarative hold. A high semantic score did not establish the desired no-question boundary.
Tests also forced a1.0 score for hold-plus-price/contract/question messages; none were served.

**Decision:** Extend the NegoCat-owned reviewed hold catalog. Match the complete reviewed utterance,
allowing only case/whitespace/NFC differences. Do not strip punctuation, drop added clauses or scan
financial values with regexes. The existing CacheCat exact path returns authored text before routing,
planning, filler selection or executor inference. Original protocol history and offer state stay intact.
BGE remains shadow-only for unreviewed paraphrases; it cannot authorize skipping the executor.

**Trade-off:** Bounded coverage and manual catalog maintenance instead of automatic semantic serving.
This is a curated static-cache expansion, not Apple's automatic verified dynamic promotion. JudgeCat
promotion remains disabled. It must not be described as fully implementing Krites.

**Verification:** Three full-recorded cache executions with actual SQLite/Qdrant/local BGE configured
completed in10.7–12.7ms with zero executor calls. A deliberately non-executing backend asserted the
bypass rather than generating responses. Ten mixed-message fixtures, unreviewed text, revocation,
conversation preservation and case/whitespace handling were checked deterministically. See
[reviewed hold report](reviewed-hold-fast-path.md) and its retained raw observations.

### Approval handoff without model synthesis

Observed: a successful `recommend_for_customer_approval` was followed by a third model call
(12.46s in the reported Studio trace) merely to paraphrase a hold message. The tool already knows
that private approval is pending. NegoCat now supplies its reviewed representative message via an
optional trusted `ExecutableTool.final_response` callback. YourMeow ends the existing graph after
all batch results are recorded when exactly one callback supplies text and all tools succeeded.
Failed tools, declined callbacks and conflicting terminal replies retain normal model handling.
The callback is application configuration, excluded from model schemas; it does not interpret model
reasoning, accept an offer or bypass validation. Original assistant/tool correlations and a final
assistant history message remain intact; `tool_response` records why synthesis was skipped.
Explicit approval is still required and no real account action is performed. Tests cover streaming,
non-streaming, validation failure and normal continuation. This removes an avoidable invocation,
not the separate model limitation where the agent fails to request approval at all.
