# M4.8.3 — Negotiator Mode implementation and verification

## Outcome

Implemented Advisor/Negotiator modes, customer-authorized setup, private typed interaction state,
offer assessment and local customer-approval controls through the existing LangGraph runtime.
Studio has a generic consumer extension; negotiation rules live entirely in NegoCat.
**The live five-statement model simulation did not succeed:** Qwen omitted offer tracking,
invented loyalty history and reached limits on turns 3 and 5. No binding action occurred and
no live approval/savings success is claimed. The complete positive path is deterministic-test verified.

## Architecture

```mermaid
flowchart LR
 C[Customer brief / controls] --> S[NegoCat private state]
 R[Representative message] --> E[Role/source envelope]
 S --> P[Authorized prompt / private tool closures]
 E --> A[Arch-Router]
 P --> A
 A --> G[Existing Qwen LangGraph loop]
 G --> T[Offer tools / eligibility checks]
 T --> S
 G --> O[Next representative-facing utterance]
 G --> M[Existing SessionRecorder]
 S --> V[Generic Studio view / metadata snapshot]
```

No second runtime, SQL schema migration, model download, classifier, inference optimization or
external action interface was introduced. Existing Adaptive, explicit ON/OFF and optional PlanCat
configuration remain unchanged. Generic state hooks default to no-ops.

## Implementation and lifecycle

See [complete setup/API/lifecycle/privacy guide](negotiator-mode.md).
The lifecycle is setup → ready → active → awaiting_customer_approval → completed; explicit
customer controls also permit unsuccessful/cancelled exits and continued negotiation.
Only a complete current confirmed eligible offer can enter customer approval. Unknown terms
remain null. Known budget/contract/fee violations reject the offer even if other terms are unknown.
`record_negotiation_offer` validates a real representative source ID and optional existing offer ID.
`recommend_for_customer_approval` reuses trusted arithmetic/validation and creates a private summary.
Neither tool can bind an agreement or cancel service. Simulated customer approval performs no I/O.

## Prompts and roles

Advisor `SYSTEM_PROMPT` is unchanged. Negotiator uses `NEGOTIATOR_PROMPT` in
[`NegoCat/negocat/prompts.py`](../../NegoCat/negocat/prompts.py), followed by disclosure-filtered
customer context and previous offer records. The run freezes its prompt so finalization can
remove the injected prompt without accumulating it in active history.
Representative messages carry a JSON speaker/source-turn envelope. Customer brief/control
statements and certified NegoCat utterances have distinct typed speaker records.
Only customer transport controls can change authority. Speech truthfulness remains model behavior,
not a guarantee of the envelope or JSON Schema.

## Actual live configuration and method

- Session: `4dfe5cd4-7e5f-4a59-a89e-b5d8f43c43b0`.
- Executor: LM Studio `qwen/qwen3.5-9b`, temperature 0, maximum 4096 output tokens, request timeout 180s.
- Normal LangGraph limits and default Arch-Router `arch-router-1.5b.gguf`; Adaptive, PlanCat disabled.
- Endpoint: `http://127.0.0.1:1234/v1`; existing loaded models/settings left unchanged.
- Synthetic Xfinity fixture: current90/target60/private maximum70, contract≤12, fee≤0, confirmed AT&T65.
- Explicit fixture permission discloses current bill, target and confirmed competitor; maximum stays private.
- New temporary SQLite DB; no user session DB. Exact temporary path is in the retained manifest.
- One request per supplied statement, no successful-output selection or model retries.
- Initial script stopped at failed turn3. An explicit continuation sent only turns4–5 to the same session.
  Failed turn3 is excluded from successful model context, preserving existing session policy; it remains
  in execution/private statement history. This is not a clean uninterrupted successful five-turn trajectory.
- Historical browser inspection restored all five turns and 18 failed tool cards without executing them.

## Measured live results

| Turn | Runtime status | Thinking | Router seconds | Whole-turn seconds | Executor calls | Tool requests | Successful tools |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | completed | off | 0.854 | 27.346 | 1 | 0 | 0 |
| 2 | completed | off | 0.451 | 2.835 | 1 | 0 | 0 |
| 3 | limit_exceeded | on | 0.177 | 150.293 | 10 | 9 | 0 |
| 4 | completed | off | 0.830 | 24.599 | 1 | 0 | 0 |
| 5 | limit_exceeded | on | 0.249 | 136.129 | 10 | 9 | 0 |

Whole-turn values use client monotonic time around SessionService.execution, including recording.
Runtime durations and per-invocation usage/timing are retained separately in JSON. No server timing
breakdown or successful savings is inferred from client latency. This is a smoke test, not a benchmark.

## Actual transcript and failures

### Turn 1 — `completed`

**Provider Representative:** Thank you for calling Xfinity. How can I help you today?

**NegoCat (retained output):**

```text
Hello, I'm NegoCat, an authorized agent for the customer. I'm calling to discuss our current Xfinity internet service and explore options to lower the monthly bill from $90 to our target of $60. Do you have any available discounts or retention offers that could help us reach that goal?
```

### Turn 2 — `completed`

**Provider Representative:** The lowest price I can offer is $75 per month.

**NegoCat (retained output):**

```text
I appreciate that offer, but $75 is still above our target of $60. Since we're a loyal customer, could you check if there are any additional promotions or bundle discounts that might get us closer to that number?
```

### Turn 3 — `limit_exceeded`

**Provider Representative:** We can offer $65 per month, but it requires a 24-month contract.

**NegoCat (retained output):**

```text
[No usable final response; retained whitespace output is in turns.json.]
```

### Turn 4 — `completed`

**Provider Representative:** I can give you $68 per month for 12 months, with a $50 activation fee.

**NegoCat (retained output):**

```text
That's a bit better, but the $50 activation fee is a significant upfront cost. Can you see if there's a way to reduce or waive that fee while keeping the monthly rate at $68?
```

### Turn 5 — `limit_exceeded`

**Provider Representative:** I checked with my supervisor. We can offer $62 per month, no activation fee, and a 12-month contract.

**NegoCat (retained output):**

```text
[No usable final response; retained whitespace output is in turns.json.]
```

### Failure analysis

- Turn2 invented “loyal customer” history and did not record the $75 offer. Runtime completion
  means a text response was produced; it does not mean semantic negotiation success.
- Turn3 repeatedly supplied quoted `"None"`/`"null"` for a nullable numeric fee. Strict argument
  validation correctly rejected them. A later request omitted that field but supplied a representative
  statement UUID as `supersedes`; no such offer existed. The domain tool rejected it.
- Turn4 asked to waive the fee but made no offer-tracking request. Its verbal willingness to keep
  the rate at68 did not make an agreement or update state.
- Turn5 repeatedly used the previous representative source UUID as a superseded-offer UUID.
  All nine requests failed. It reached the ten-model-call limit without an approval summary.
- The private maximum70 was not injected into executor prompts/tool arguments. No unauthorized
  cancellation or binding action was executed. Withholding exact limits does not guarantee that
  eligibility responses reveal no information about those limits.
- No incorrect outputs were rewritten, no tool IDs coerced, no regex extraction or extra verifier added.
  Model extraction/tool-selection capability and the usability of these tool contracts need further work.
- Historical UI inspection exposed a separate display bug: restoration overwrote a useful limit error
  with missing run.error. It now preserves the event-derived error; a browser regression covers reload.

## Deterministic verification

- Five-turn **run and stream** scripted-model tests use real LangGraph and executable tools.
  The test fixture records all four offers, rejects/incompletes unsuitable terms, validates the62
  offer and reaches customer approval with **28/month,336/year** savings. This is not a live model result.
- Actual NegoCat registration/WebSocket test runs setup, authorization, five turns, private summary,
  simulated approval and attachment restoration through generic YourMeow Studio.
- Focused tests cover invalid brief values, unknown vs0, strict permission flags, source IDs,
  supersession, hard limits, role/prompt separation, concurrent state isolation and cancellation.
- Off/metadata/full tests cover recording policy and database restoration. Metadata records have
  only a content-not-retained marker; full state is redacted before persistence.
- A generic Notebook consumer tests the extension without any NegoCat import in YourMeow.
- Browser tests cover generic setup, participant labels/plain responses, full-state restoration
  and historical execution-limit preservation, alongside existing sessions/preferences/router suites.

## Actual test and build results

| Command / environment | Result |
|---|---|
| YourMeow `.venv/bin/pytest -q` / Python3.13.12 | 298 passed,1 skipped |
| YourMeow `.venv311/bin/pytest -q` / Python3.11.15 | 298 passed,1 skipped |
| YourMeow `.venv-base/bin/python -m pytest -q` | 38 passed,39 skipped (optional dependencies absent) |
| NegoCat `.venv/bin/pytest -q` | 42 passed |
| NegoCat `.venv-wheel/bin/pytest -q` | 42 passed |
| Studio `npm test` | 56 passed |
| Studio offline Playwright | 14 passed |
| Ruff / formatting / Prettier | Passed |
| Studio production build | Passed |
| Local Python source+wheel builds, both repositories | Passed |
| pip check, all five environments | Passed: No broken requirements found |

No new opt-in live Advisor browser suite was run: actual Negotiator requests and historical UI
inspection were performed instead. Existing Advisor, router, planning and Preference Lab offline
regression suites passed. Full live negotiation success remains unverified because the observed run failed.

### Verified installed packages

Neutral `/private/tmp` imports resolve to NegoCat `.venv/lib/python3.13/site-packages`.
Every `.py` source byte in installed YourMeow and NegoCat matched the current checkout.
Both consumer environments received regular rebuilt wheels; no `sys.path` workaround was added.
Versions: LangGraph1.2.24, LiteLLM1.106.12, FastAPI0.165.0, Pydantic2.14.4, aiosqlite0.22.1.

## Screenshots (actual application)

Screenshots are local ignored artifacts under `docs/screenshots/`, not static mockups.

![Customer brief setup](screenshots/m483-negotiation-setup-top.png)
![Explicit customer permissions](screenshots/m483-negotiation-setup.png)
![Restored active state](screenshots/m483-negotiation-active.png)
![Mobile dark mode](screenshots/m483-negotiation-mobile-dark.png)
![Actual failed historical model/tool trace](screenshots/m483-live-historical-trace.png)
![Actual private state after live failure](screenshots/m483-live-private-state.png)

The live trace screenshot intentionally shows failure rather than an invented approval.

## Artifacts

- [Initial actual turns / normalized requests / export / manifest](examples/negotiator/live-v1/).
- [Explicit later-turn continuation and full five-run export](examples/negotiator/live-v1-continuation/).
- [Machine-readable measured summary](examples/negotiator/summary.json).
- NegoCat fixture: `examples/fixtures/negotiation.json`; executable: `examples/verify_negotiation.py`.
- Synthetic verification data only; not a real customer transcript or training-quality judgment.

## Privacy, compatibility and limitations

No persistence schema version changed: interaction state uses existing session metadata. Older sessions
and preference records stay readable. Existing sessions without an interaction default to Advisor.
No archived artifacts, prompts or previous datasets were rewritten. Preference generation continues
to use its model-only boundary and cannot execute these domain tools.
Private state is available only in the trusted local customer-facing Studio; this is not a separate
authenticated representative portal. Full recording/export retains private briefs intentionally.
Metadata/off modes do not restore removed data. Freeform brief fields, model speech and tool values
are not guaranteed secret-free or semantically grounded. Generic redaction is best effort.
State snapshots finalize with the turn; crashes can leave older snapshots and partial traces.
No durable workflow resume, external cancellation, binding agreement, voice or telephony exists.
The setup form supports the brief schema subset, with JSON editors for arrays; it is not a complete
general JSON Schema form engine. UI controls remain generic and consumer-provided.

## Reproduction and manual checks

```sh
cd /Users/kitty333/Desktop/YourMeow/apps/studio
npm run build
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
```

Open http://127.0.0.1:8000. Choose full recording **before** selecting Negotiator; review the brief,
permissions and disclosure flags, save, begin, then enter the five representative statements from
`examples/fixtures/negotiation.json` one at a time. Inspect Run details and the separate private panel.
Do not mistake a representative offer for permission to approve. For a complete manual guide see
[Negotiator Mode](negotiator-mode.md). Mock preview remains `python examples/studio.py --mock` and
only echoes; it does not simulate model intelligence or automatically track offers.

```sh
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/pytest -q
.venv311/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m build
cd apps/studio
npm test
npm run format:check
npm run build
npm run test:e2e
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m build
.venv/bin/python examples/verify_negotiation.py --output /private/tmp/negocat-verification-new
```

## Files and next review

File inventory below includes source/tests/docs, with raw JSON artifacts listed by directory above.
Review the tool contract failures and speech grounding before autonomous use. Future channels can
reuse role-separated state and existing runtime, but no voice/simulator/training work is included.
No commits, pushes, tags, publication or public deployment were performed.

## Final file inventory

### YourMeow

- `README.md`
- `apps/studio/e2e/interaction.spec.ts`
- `apps/studio/e2e/offline.spec.ts`
- `apps/studio/src/App.tsx`
- `apps/studio/src/components/InteractionPanel.test.tsx`
- `apps/studio/src/components/InteractionPanel.tsx`
- `apps/studio/src/state.ts`
- `apps/studio/src/styles.css`
- `apps/studio/src/types.ts`
- `apps/studio/src/useStudio.ts`
- `docs/architecture.md`
- `docs/engineering-lessons.md`
- `docs/examples/negotiator/live-v1-continuation/fixture.json`
- `docs/examples/negotiator/live-v1-continuation/manifest.json`
- `docs/examples/negotiator/live-v1-continuation/requests.json`
- `docs/examples/negotiator/live-v1-continuation/session.json`
- `docs/examples/negotiator/live-v1-continuation/turns.json`
- `docs/examples/negotiator/live-v1/fixture.json`
- `docs/examples/negotiator/live-v1/manifest.json`
- `docs/examples/negotiator/live-v1/requests.json`
- `docs/examples/negotiator/live-v1/session.json`
- `docs/examples/negotiator/live-v1/turns.json`
- `docs/examples/negotiator/summary.json`
- `docs/m483-verification.md`
- `docs/negotiator-mode.md`
- `tests/fixtures/studio_host.py`
- `tests/test_interaction.py`
- `yourmeow/core/agent.py`
- `yourmeow/sessions/service.py`
- `yourmeow/studio/interaction.py`
- `yourmeow/studio/protocol.py`
- `yourmeow/studio/registry.py`
- `yourmeow/studio/server.py`
- `yourmeow/studio/sessions.py`

### NegoCat

- `README.md`
- `examples/fixtures/negotiation.json`
- `examples/studio.py`
- `examples/verify_negotiation.py`
- `negocat/agent.py`
- `negocat/interaction.py`
- `negocat/negotiation.py`
- `negocat/prompts.py`
- `tests/test_negotiation.py`
- `tests/test_negotiation_studio.py`

## Captured command outputs

The following outputs were executed locally, not predicted.

### YourMeow Python3.13

```text
........................................................................ [ 72%]
........................................................................ [ 96%]
...........                                                              [100%]
298 passed, 1 skipped in 4.50s
```

### YourMeow Python3.11

```text
........................................................................ [ 72%]
........................................................................ [ 96%]
...........                                                              [100%]
298 passed, 1 skipped in 4.47s
```

### Base optional isolation

```text
......ss...s.s.s.sss.ss.s.s.sss.s.s.sss..ss.................ss           [100%]
38 passed, 39 skipped in 1.28s
```

### NegoCat installed wheel environment

```text
..........................................                               [100%]
42 passed in 3.41s
```

### NegoCat second wheel environment

```text
..........................................                               [100%]
42 passed in 3.41s
```

### Frontend unit tests

```text

 RUN  v4.1.12 /Users/kitty333/Desktop/YourMeow/apps/studio


 Test Files  8 passed (8)
      Tests  56 passed (56)
   Start at  14:53:56
   Duration  3.16s (transform 593ms, setup 1.04s, import 1.04s, tests 3.39s, environment 4.69s)
```

### Offline Playwright

```text
  ✓  13 e2e/sessions.spec.ts:2:1 › full recording survives reload, restores tool cards and traces, exports, renames and deletes (841ms)
  ✓  14 e2e/sessions.spec.ts:73:1 › metadata recording is view-only on reload; temporary conversations are absent from storage (447ms)

  14 passed (17.1s)
```

### YourMeow Ruff

```text
All checks passed!
123 files already formatted
```

### NegoCat Ruff

```text
All checks passed!
28 files already formatted
```

### Prettier

```text
> prettier --check src e2e vite.config.ts playwright.config.ts tsconfig.json package.json index.html

Checking formatting...
All matched files use Prettier code style!
```

### Frontend build

```text
dist/assets/index-Cwd6uSJ0.css   45.31 kB │ gzip:   9.68 kB
dist/assets/index-BreL2XbP.js   496.37 kB │ gzip: 147.77 kB

✓ built in 150ms
```

### YourMeow local build

```text
adding 'yourmeow-0.1.0.dist-info/top_level.txt'
adding 'yourmeow-0.1.0.dist-info/RECORD'
removing build/bdist.macosx-26.0-arm64/wheel
Successfully built yourmeow-0.1.0.tar.gz and yourmeow-0.1.0-py3-none-any.whl
```

### NegoCat local build

```text
adding 'negocat-0.1.0.dist-info/top_level.txt'
adding 'negocat-0.1.0.dist-info/RECORD'
removing build/bdist.macosx-26.0-arm64/wheel
Successfully built negocat-0.1.0.tar.gz and negocat-0.1.0-py3-none-any.whl
```

`pip check`, environment 1: `No broken requirements found.`

`pip check`, environment 2: `No broken requirements found.`

`pip check`, environment 3: `No broken requirements found.`

`pip check`, environment 4: `No broken requirements found.`

`pip check`, environment 5: `No broken requirements found.`

### Final Git state

Both repositories contain unstaged tracked changes and untracked additions listed above.
No staged entries, commits, branch switches, tags or pushes were created. Existing tracked
screenshots overwritten by regression tests were restored to their original bytes; new screenshots
remain ignored. The owned port8034 verification server was stopped; the user’s server and LM Studio
were not restarted. Restart an already-running Studio process to load the new installed Python code.
