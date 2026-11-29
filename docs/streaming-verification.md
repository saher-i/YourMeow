# Negotiator chat and provisional response streaming

## Investigation

The saved run matching the interrupted-chat symptoms (cbb3831b-7217-45b2-9330-afabe8e376c3)
was cancelled after104.93s. A later Negotiator run (b042a003-e144-4508-a174-7d02e560399a)
completed in14.46s for its model invocation. Those records establish cancellation versus completion,
not whether Stop or a disconnected client caused the cancellation. No automatic rerun or transcript
repair was performed. This is separate from the UI limitation: structured responses previously withheld
all user-visible text until final JSON validation, making the wait look stalled.

## Implemented

- The shared action adapter can read a provisional root respond/content string from incremental JSON.
  It handles fragmented keys, quotes/escapes, Unicode escapes and split surrogate pairs without parsing
  or executing partial tool calls. It never extracts provider reasoning fields.
- LiteLLMBackend emits those decoded text deltas as they arrive. The existing runtime marks model
  deltas provisional. Completion still strictly validates the full envelope and all tool arguments.
  The final response is not appended twice; only an un-emitted suffix is sent if needed.
- Studio displays Streaming draft · awaiting validation, in plain escaped text for both Advisor and
  Negotiator modes. The certified final response replaces it. Failure, cancellation, disconnect, a new
  model invocation or tool execution clears draft state. Drafts never reconstruct future model history.
- Cancellation now reads Run cancelled rather than the generic Run interrupted label. Disconnection/
  recovered interruption retains the interrupted label. This does not claim a user pressed Stop.
- First-visible-text metrics now measure the first decoded response text, not the first raw JSON token
  or the end of validation. Tool-only actions still have no fabricated visible-text time.

This is a framework/Studio change. NegoCat prompts, briefs, negotiation policies, router settings,
PlanCat settings, token budgets and runtime limits were not changed. No engine patch, hidden retry,
reasoning-channel extraction or automatic thinking override was introduced.

## Actual live Negotiator verification

Existing MLX Serve Qwen3.5-9B4bit; structured envelope v2; original checked-in Xfinity brief fixture;
one representative greeting; explicit OFF as a controlled test, not a changed application default.
A dedicated temporary full-recording database was used, never the user's DB for verification writes.

- First runtime response-text delta:3.759s.
- Completed validated run:6.433s.
- Text deltas:66.
- Streamed text exactly matched final content; no duplicate final text.
- Tool calls:0 (the greeting needed none).
- Status:completed.

Actual output, preserved without correction:

> Hi Alex, this is NegoCat calling on behalf of the customer. The customer is currently paying $90 per month for Xfinity Internet and would like to stay with us. They are interested in a discount to get closer to their target of $60 per month. Do you have any current promotions or retention offers available?

The phrase stay with us is awkward representative-facing wording; this test does not establish perfect
negotiation quality. The fixture explicitly permits disclosure of the current bill and target. Raw
normalized run/session data and timings are in [streaming artifacts](examples/constrained-tools/streaming-v1/).
These are runtime timing measurements, not live-browser paint timings or a controlled speedup benchmark.

## Verification

Python3.13 and3.11:350 passed,1 skipped each. Frontend:62 passed. Offline browser:16 passed. NegoCat:44 passed in each installed-wheel environment. Base optional-dependency environment:38 passed,41 skipped. Production build, Ruff, Prettier and local wheel build passed. Consumer wheels were reinstalled and source bytes verified. Output summaries are recorded in verification-outputs.txt alongside the artifacts. New focused tests prove
text arrives before completion, final text is not duplicated, reasoning is excluded, tools never execute
from drafts, cancellation closes the provider stream, JSON escape boundaries are handled and draft
state clears on terminal/disconnect/model transitions. The browser test observes a draft, cancels it,
then observes a second draft replaced by one final answer.

## Manual use and limits

Restart the existing Studio process to load the new Python package and refresh the browser:

```bash
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --provider mlxserve --tool-calling structured --session-db ~/.yourmeow/sessions.sqlite3
```

Keep the existing inference servers as configured. Adaptive remains the default; ON can still spend
considerable time thinking before any response text exists. Hidden reasoning tokens are not shown.
The new waiting message explains this. Tool proposals and partial JSON remain private; they appear as
validated tool lifecycle cards only after complete validation. A draft is not a guarantee of a successful
completion. No guarantee that server-side work or synchronous tool threads immediately stop on cancel
has been added. Nothing was committed, pushed or published.
