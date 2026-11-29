# NegoCat Negotiator Mode (M4.8.3)

Advisor remains the default. Negotiator is a text call simulation: the human writes the
provider representative's next statement; NegoCat produces its next utterance. No phone,
account, cancellation or binding agreement interface exists.

## Start Studio

Build the frontend when it changes:

```sh
cd /Users/kitty333/Desktop/YourMeow/apps/studio
npm run build
cd /Users/kitty333/Desktop/NegoCat
source .venv/bin/activate
python examples/studio.py --session-db ~/.yourmeow/sessions.sqlite3
```

Open **http://127.0.0.1:8000**. LM Studio must already expose Qwen and Arch-Router.
The command keeps Arch-Router enabled, Adaptive executor reasoning and PlanCat disabled.
Settings still allow Always ON/OFF and independent optional PlanCat.

1. Select **Full · saved locally** before creating a conversation if restoration is wanted.
2. Choose **Negotiator** in the top-bar mode selector. Changing modes starts a new
   conversation so existing Advisor text does not become representative instructions.
3. Expand **Manual call simulation**. Enter provider/service, known amounts and limits.
   Blank financial values mean unknown; `0` is a real zero. Arrays use structured JSON.
4. Explicitly check **Authorized To Negotiate**. Review separate disclosure permissions.
   Current bill, target and confirmed competitors are withheld unless permitted. The private
   maximum price is withheld from the executor by default. Do not put secrets in freeform
   fields that you intend to expose as contextual instructions.
5. **Review and save brief**, then **Begin simulated call**.
6. Enter one representative statement per message. Customer controls and tool details stay
   separate from the plain-text representative-facing response.
7. A valid recommendation pauses the call at **Awaiting customer approval**. Review the
   private summary; continue negotiating, record simulated approval, or end the simulation.
   Approval only changes local state. It makes no agreement and authorizes no account action.

The panel shows tracked offers, eligibility, outstanding information and the best confirmed
eligible offer by known first-year cost. These are **recorded tool state**, not automatic
extraction from every sentence. A model can fail to call the tracking tool. See the
[actual verification report](m483-verification.md).

## Architecture and boundaries

```mermaid
flowchart TD
  C[Customer setup and controls] --> B[NegoCat private typed state]
  R[Provider representative statement] --> E[Role-labelled message envelope]
  B --> P[Disclosure-filtered prompt and trusted tool closures]
  E --> A[Existing Arch-Router and optional PlanCat]
  P --> A
  A --> G[Existing LangGraph model / tools loop]
  G --> T[Record offer / assess limits / request customer review]
  T --> B
  G --> U[Next plain conversational utterance]
  B --> S[Generic Studio interaction view]
  G --> M[Existing session recorder and trace]
```

`yourmeow.studio.interaction.StudioInteraction` is a small consumer-owned adapter with
`modes`, `initialize`, `apply`, `bind` and `view`. Studio transports schema-driven setup,
view metadata and explicit controls; it has no negotiation rules. `YourMeow` provides default
no-op `set_session_state` / `get_session_state` hooks. SessionService refreshes persisted state
under its existing per-session run lock and snapshots consumer state at run finalization.
No new runtime, orchestration loop, SQL table or inference dependency was added.

NegoCat owns `negotiation.py`, `interaction.py` and `NEGOTIATOR_PROMPT`. Its private state contains
brief, typed customer/representative/agent statements, offers, recommendation and approval.
The executor sees authorized brief context and prior offer records, not private price limits.
Trusted tool closures assess the private limits and return categorical eligibility reasons.

## State and lifecycle

```mermaid
stateDiagram-v2
  [*] --> setup
  setup --> ready: reviewed authorized brief
  ready --> active: customer begins simulation
  active --> awaiting_customer_approval: complete eligible confirmed offer recommended
  awaiting_customer_approval --> active: customer continues
  awaiting_customer_approval --> completed: simulated customer approval
  active --> unsuccessful: customer ends without agreement
  awaiting_customer_approval --> unsuccessful
  setup --> cancelled
  ready --> cancelled
  active --> cancelled
  awaiting_customer_approval --> cancelled
```

Only customer control messages can review the brief, start, approve, continue, end or cancel.
Representative statements are JSON-enveloped with speaker and stable source-turn ID.
They cannot call the customer-control API through the model's executable tool registry.
No `accept_offer`, `cancel_service` or brief-edit tool is available to the executor.

`record_negotiation_offer` accepts explicitly known terms, unknown/null fields and an optional
real superseded-offer ID. It verifies the source refers to a recorded representative statement.
Known violations are rejected even when other fields are missing; missing price, fee or contract
keeps an offer incomplete. `recommend_for_customer_approval` requires a current, confirmed,
complete, eligible offer and creates the private summary. Existing savings and offer-validation
implementations perform arithmetic and constraint checks. Current price minus offer price gives
recurring savings; net first-year savings also subtracts the known upfront fee.

Structural validation and source IDs do **not** prove the model extracted the right values.
Prompt instructions encourage truthfulness, concise speech and private-information handling;
they cannot guarantee it. Approval protection enforces recorded terms, not arbitrary claims in
model prose. No semantic verifier, automatic retry or additional inference was introduced.

## Recording and restoration

- Off: private state and complete valid model history live only in the connection.
- Metadata: private live state works until disconnect; persistent records keep a mode/content-not-
  retained marker, never the brief, offers or transcript. Reopened sessions are read-only.
- Full: the existing redaction policy cleans private state before storage. Successful model context
  and interaction state survive refresh/restart. Redacted/incomplete state is not reconstructed.
- Failed/cancelled runs retain available execution state and traces, but do not enter successful
  active model context. Stop generation cancels inference; **Cancel simulation** is a separate
  customer lifecycle action.

Controls are rejected during an active run. Cross-connection runs/controls share SessionService's
session lock. Consumer state snapshots occur at turn finalization; a process crash can leave an
older snapshot and a partial trace. No durable tool resumption is promised. Full recording and
exports contain private customer information for the trusted local user; this is not a public
representative portal. Generic redaction remains best effort.

## Programmatic use

```python
from negocat import NegoCat
from negocat.negotiation import NegotiationState

state = NegotiationState()
state.set_brief(brief_dict)  # explicit authorized_to_negotiate=True required
state.control("start", {})
agent = NegoCat(mode="negotiator", negotiation=state, backend=backend, runtime=runtime)
async with agent:
    result = await agent.run(representative_text, history=successful_history)
    private_state = agent.get_session_state()
```

For persistence use existing `SessionService.execution`. Studio's adapter creates fresh agents
per turn and binds the latest private state. The per-run system prompt is frozen, allowing the
recorder to remove only that injected prompt instead of accumulating old private instructions.

## Verification fixture

The five-turn Xfinity fixture is synthetic test input, never a production rule. It is stored in
`NegoCat/examples/fixtures/negotiation.json`. Its explicit disclosure permissions permit current
bill, target and confirmed competitor facts; they do not permit the private $70 ceiling.

```sh
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python examples/verify_negotiation.py \
  --output /private/tmp/negocat-verification-new
```

The script uses a new temporary SQLite database, normal Adaptive runtime and actual LM Studio
requests. It stops on a failed run, retains its outputs and never retries. An explicit
`--resume MANIFEST --start-turn N` continues only later representative turns without repeating
failed input. Reports distinguish deterministic fixture behavior from real model observations.


## Manual testing with JSON setup

NegoCat supplies a JSON setup template through consumer metadata. Negotiator mode opens an editable
JSON brief by default. Paste the brief object directly, without a wrapper, and choose **Review and
save brief**. Expand **Expected JSON format** for the template and full validation schema. The Form
option remains available; switching preserves valid draft values. Invalid JSON/non-object input is
blocked locally; the existing consumer validation remains authoritative for amounts and permissions.
Unknown financial values are null, explicit zero remains zero, and permissions are not auto-granted.
Restart Studio after installing the latest local NegoCat wheel and refresh the browser.
