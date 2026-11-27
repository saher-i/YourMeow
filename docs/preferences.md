# Preference Lab · M4.5

Preference Lab collects model-invocation preferences. It does not run agent trajectories,
judge responses automatically, or train models. Studio is an adapter; the same service is
usable by Python applications without FastAPI, React, LiteLLM or a model server installed.

## Install and open

There is no new dependency extra. Memory storage uses existing base dependencies; SQLite
uses `sessions`; actual inference uses `llm`; the browser host uses `studio`.

```sh
pip install -e '.[llm,runtime,studio,sessions,dev]'
cd apps/studio
npm ci
npm run build
```

Register agents normally and launch Studio with its existing SessionService/SQLite
configuration. Click **Preferences** in the sidebar. NegoCat's exact local commands are
in its README. Studio without a configured session repository explains that storage must
be configured. A MemoryRepository supports temporary preferences; persistence requires
SQLite. No API key is accepted by the browser settings.

## Architecture and boundaries

```mermaid
flowchart TD
    Source[Exact recorded invocation or custom input] --> Service[PreferenceService]
    Service --> Generator[CandidateGenerator]
    Generator --> Backend[ExecutionBackend.run]
    Backend --> Candidates[Normalized candidate responses]
    Candidates --> Lab[Studio Preference Lab or Python client]
    Lab --> Label[Explicit human selection]
    Service --> Repository[PreferenceRepository]
    Label --> Repository
    Repository --> Memory[MemoryPreferenceRepository]
    Repository --> SQLite[SQLitePreferenceRepository]
    SQLite --> Shared[M4 connection, transaction lock and writer lease]
    Repository --> Export[Native or text-only DPO JSONL]
```

CandidateGenerator receives only configuration, immutable canonical messages, tool
definitions and an ExecutionBackend. Its implementation never imports a graph, agent
runtime, registry or tool executor. A proposed tool call is stored and displayed **not
executed**. Recorded tool results may be input history, but their actions are not repeated.
Studio creates a registered agent to obtain its backend and closes that facade afterwards;
it does not invoke `agent.run()` or `agent.stream()` for preference generation.

## Exact context construction

For a recorded source, choose session → turn → exact model invocation. Each invocation
has its own actual ordered input messages and tool definitions. The original response is
not appended to those inputs. Original-versus-generated imports that response separately
as a completed candidate with its recorded configuration and provenance.

Sources must be full, restorable, unredacted, successfully completed M4 recordings with
complete invocation inputs. Metadata-only, failed, incomplete and redacted sources are
rejected with an explanation. Assistant tool requests and result IDs must form a complete
protocol sequence. A selected turn can contain several eligible invocations.

Custom input uses the registered agent's system prompt, optional structured Message
history, the new user message and optionally its tool definitions. Saving context requires
an explicit persistence acknowledgment. It is not copied from rendered chat text.

The context fingerprint is SHA-256 over deterministic JSON of messages and tools, excluding
model sampling settings. Both requests receive independent copies of the same canonical
context; mutation is detected. `equivalence=canonical_inputs` describes this guarantee.
LiteLLM/provider transformations and different chat templates are **not** guaranteed to
produce identical tokenization. Providers rejecting a feature yield a failed candidate;
there is no undocumented prompt fallback, truncation or provider substitution. Fingerprints
are provenance, not anonymization or proof of model reproducibility.

## Data model

All record payloads have schema version `1.0`, stable UUIDs and UTC timestamps.

| Record | Responsibility |
| --- | --- |
| PreferenceDataset | Name, description, optional agent filter, full recording policy, synthetic-verification flag |
| PreferenceExample | Shared messages/tools, fingerprint, agent identity, custom or exact M4 source references |
| CandidateResponse | Generated/recorded source, requested public model config, normalized response, status, duration/error and redaction flag |
| PreferenceComparison | Two candidate IDs, stable randomized display order, lifecycle status, blind mode and canonical-input equivalence |
| PreferenceLabel | Human outcome, chosen/rejected UUIDs, rationale/tags, optimistic revision and previous decision snapshots |

Lifecycle: candidates/comparisons start pending, become generating, then completed, failed
or cancelled. Sequential generation avoids concurrent loading pressure on local servers.
A successful first candidate survives a second failure. Regenerating a failed candidate
creates a new comparison and new candidate ID, reusing the successful candidate. Historical
terminal candidates, context and comparison membership/order are immutable.

On restart, an abandoned generating comparison is marked cancelled with
`process_interrupted`; inference and tools are never resumed. Shutdown cancels and awaits
generation tasks. Cancellation propagates to the backend; the framework cannot establish
that the inference server has immediately stopped its underlying generation.

## SQLite migration and concurrency

Opening a schema-v1 database applies migration **1 → 2** transactionally under M4's existing
single-process writer lease. Existing eight M4 tables and records are preserved. New tables
are `preference_datasets`, `preference_examples`, `preference_candidates`,
`preference_comparisons`, and `preference_labels`. See
[complete schema](sessions-schema.sql) and [migration SQL](preferences-schema.sql).

The preference adapter borrows the M4 SQLiteRepository's connection, async lock and lease;
it does not introduce a second writer. Standalone use owns/releases that same lease.
Stop a Studio writer before using the programmatic writer against its database. Unknown
database or record schema versions are rejected rather than guessed or reset.

Label writes are transactional compare-and-swap: `expected_revision=0` creates the label;
editing requires its current revision. Stale edits receive a conflict and must reload.
One current label per comparison prevents inflated counts; prior decisions remain in its
history. Preference counts are comparisons, not historical label revisions.

## Studio workflow

1. Create/open a named dataset. Verification datasets must be marked synthetic.
2. Select a recorded invocation or enter custom input. Inspect messages and tool schemas.
3. Configure each candidate independently, or import the original as candidate setup 1.
   Provider/model/endpoint/temperature/token limit use existing ModelConfig validation.
   Seed is not supported by the existing connector and is not advertised.
4. Acknowledge storing the context. Non-local inference additionally requires explicit
   acknowledgment, including remote URLs configured for nominally local providers.
5. Generate. Model-only calls run sequentially; cancellation and errors remain visible.
6. Read blind A/B responses and proposed tool cards. Choose A/B, tie, neither or skip;
   optionally add human rationale and generic tags. Save waits for actual persistence.
7. Inspect provenance after saving. Reopen/edit, filter comparisons, export or delete.

Display order is randomized once and stored. Labels reference candidate UUIDs, never a
left/right index. Model identifiers, original/generated source and detailed provenance are
hidden in the comparison payload until a label exists. The person configuring models can
still infer identities from setup/output; this is not a controlled double-blind study.
Label edits have `review_blind=false` because provenance may already have been revealed;
the original revision preserves its original blind state.

Rationales and tags are human annotations. The service accepts only `label_source=human`
today. Models reserve separate AI judge provenance fields for future JudgeCat, but no AI
judging, fabricated human labels or automatically generated rationales are implemented.

## Python API without Studio

```python
from contextlib import asynccontextmanager
from yourmeow import ModelConfig
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.preferences import PreferenceService, SQLitePreferenceRepository
from yourmeow.preferences.export import export_dataset
from yourmeow.sessions.sqlite import SQLiteRepository


@asynccontextmanager
async def backend(agent_id, config):
    connector = LiteLLMBackend(max_retries=0)
    try:
        yield connector
    finally:
        await connector.aclose()


async def compare(database_path, invocation_id):
    source = SQLiteRepository(database_path)
    service = PreferenceService(SQLitePreferenceRepository(source), sources=source)
    await service.start()
    try:
        dataset = await service.create_dataset("My preferences")
        example = await service.create_from_invocation(dataset.id, invocation_id)
        # These are caller choices, not framework defaults.
        a = ModelConfig(
            provider="lmstudio",
            name="YOUR_LOADED_MODEL",
            base_url="http://127.0.0.1:1234/v1",
            temperature=0,
        )
        b = a.model_copy(update={"temperature": 0.8})
        comparison = await service.create_comparison(example.id, a, b)
        await service.generate(comparison.id, backend)
        # Inspect both responses, then obtain an actual human decision.
        candidates = [
            await service.required("preference_candidates", candidate_id)
            for candidate_id in comparison.display_order
        ]
        return dataset.id, comparison.id, [c.response for c in candidates]
    finally:
        await service.aclose()
```

After a genuine decision, reopen the service and call
`service.label(comparison_id, outcome="preferred", chosen_candidate_id=chosen_id,
label_source="human", reason=human_reason, expected_revision=0)`.
`await export_dataset(service, dataset_id, format="native")` returns JSONL and exclusion
statistics. `create_custom(...)` accepts public Message/ToolDefinition values directly.
Backend factories are async context managers and own backend cleanup. Secrets supplied in
ModelConfig stay private to the running service, not persisted snapshots; configure a
server-owned credential resolver to regenerate after restart.

The complete interactive example is [examples/preferences.py](../examples/preferences.py):

```sh
python examples/preferences.py --session-db ~/.yourmeow/sessions.sqlite3 \
  --invocation-id INVOCATION_ID --provider lmstudio --model YOUR_LOADED_MODEL \
  --base-url http://127.0.0.1:1234/v1 --output /YOUR/LOCAL/EXPORT/DIRECTORY
```

`--original` imports the recorded response as setup 1. `--mock` is an explicit synthetic
fixture. Scripted `--selection` requires `--synthetic` or `--mock`; it is not real human
judgment. `--allow-cloud` is required for non-local inference.

## Exports and validation

Both formats export only valid strict chosen/rejected preferences. Ties, neither, skips,
unlabeled/incomplete/failed candidates, identical semantic outputs, empty output, duplicate
unordered pairs, fingerprint mismatches and redacted/policy-ineligible records are excluded.
Provider-generated tool call IDs are ignored for semantic equality, but preserved in native
output. Unknown schema versions fail validation rather than producing an invented record.
All serialization is canonical JSON with stable ordering. Repeated unchanged exports are
byte-identical. Missing provider metadata remains null, not zero or fabricated.

**Native schema 1.0** retains exact prompt/tools, structured chosen/rejected outputs,
orientation IDs, source references, agent identity, candidate configurations/responses,
human label/revision history, policies, display order and equivalence. It preserves tools.

**DPO-oriented** targets the explicit conversational `prompt`, `chosen`, `rejected` arrays
documented by [Hugging Face TRL dataset formats](https://huggingface.co/docs/trl/dataset_formats).
Only system/user/assistant text-only context with no tool definitions, history or proposals
is eligible. Tool-related examples remain available in native JSONL and are explicitly
excluded as `tool_context_not_supported` from this format. No tool data is silently flattened.
This does not promise compatibility with every tokenizer/chat template or training library.

The API result contains `schema_version`, `format`, `jsonl`, `synthetic_included` and
statistics: total contexts/examples, total comparisons, exported strict preferences,
excluded comparisons and reason counts. `excluded_examples` is a comparison-count alias.
DPO lines intentionally contain only the three trainer-facing fields; the result envelope
versions the export. Export statistics are shown before download.

Synthetic verification records are excluded by default. `include_synthetic=true` is an
explicit verification-only override. DPO lines themselves have no provenance field; keep
verification files separate and never treat these test selections as training judgments.
Human labels also require future filtering/adjudication; strict preference is not a quality
certificate and no chosen/rejected labels are inferred automatically.

## Privacy and deletion

Preference persistence is explicit full-content recording. M4 policies redact sensitive
fields, configured patterns, known registered credentials and supported environment API
secrets before writes. Context changed by redaction is rejected instead of claimed exact;
redacted generated outputs are visible but excluded from strict exports. Credential-bearing
URLs and browser API keys are rejected. Generic redaction cannot identify every secret in
arbitrary text. Do not submit sensitive data unless the chosen policy/provider is suitable.

Source-derived examples reference their session and invocation with cascading deletion.
Deleting a source session removes derived examples, candidates, comparisons and labels;
the dataset may remain empty or retain unrelated custom comparisons. Custom contexts are
independent explicit copies. Dataset deletion removes its records; comparison deletion
cleans orphan contexts/candidates. Copies already downloaded are user-controlled. Logical
deletion is not forensic erasure from SQLite pages, WAL, backups or exported files.

Studio remains a trusted localhost-only single-user app with origin restrictions. Stored
IDs are not authentication. No public hosting, analytics or external dataset upload exists.

## API and limits

REST under `/api/preferences`: datasets GET/POST, dataset GET/PATCH/DELETE, source
session inspection, registered-agent context, examples POST/GET, comparisons POST/GET/
DELETE, generate/cancel/regenerate POST, label PUT and dataset export GET. Bodies use typed
validation; list/detail APIs support pagination and label filtering. Generation uses a
simple polled in-process job, one preference generation job per service, not a task broker.
Chat remains a separate existing runtime path. Preference jobs are cancelled on server
shutdown, not automatically on browser refresh/disconnect, and can be reopened/cancelled.

Current limits: no inference-token streaming in comparisons (generation statuses are polled),
no full trajectory comparison, model-specific capability equivalence remains provider-dependent,
no seed, no durable generation resumption, no dataset import/merge, and no automated judge or
training. Dataset overview counts/exports scan a dataset; this targets local collections,
not distributed annotation scale. Settings changes require a new comparison; regeneration
preserves the failed candidate's configuration and all historical identities.

See [actual M4.5 verification](m45-verification.md) for tests, live model limitations,
screenshots and evidence.
