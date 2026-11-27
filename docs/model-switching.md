# LM Studio model discovery and switching · 2026-11-27

Studio settings now offers a dynamically populated **Available models** dropdown alongside
the existing editable **Model identifier** field. No prompts, grounding logic, model
downloads or provider inference abstraction were changed in this update.

## Implementation

- `yourmeow/studio/models.py`: validated, metadata-only
  `POST /api/agents/{agent_id}/models` with LM Studio provider/alias and optional base URL.
  It queries the selected OpenAI-compatible base URL plus `/models`, with a five-second
  timeout, no redirects or environment proxies, and sanitized failures. Returned data is
  only unique model IDs; no headers, SDK payloads or credentials reach the browser.
- The registered server-owned credential is used only for the same LM Studio endpoint.
  Invalid URLs, credential-bearing URLs, unregistered agents and non-LM providers are rejected.
  Existing origin restrictions cover this POST endpoint. No new dependency is required.
- Settings cancels/ignores stale discovery requests on endpoint/provider changes, offers
  explicit refresh, and preserves custom identifiers if the server is unavailable.
- The existing Send → registered factory → ExecutionBackend flow receives the selected
  config on each subsequent run. It captures settings for that run rather than modifying
  an active invocation. SessionService retains the same ordered successful history.
- Current selection stays visible in the conversation; per-turn labels also show the model.
  Refresh/restoration uses the last retained requested model when no explicit UI override
  exists. Restored settings select only public fields, excluding recorder-only settings
  such as request_timeout from browser commands.
- M4 already records per-run configuration and each invocation's requested/reported model;
  tests verify both through actual LiteLLM normalization and runtime recording. No schema
  migration or new invocation record was needed.

The [official LM Studio documentation](https://github.com/lmstudio-ai/docs/blob/main/1_developer/3_openai-compat/models.md)
was consulted through Context7. `/v1/models` reports visible models and can include all
downloaded models with JIT loading. The UI calls them **available**, not **loaded**. The
endpoint does not reliably identify chat versus embedding models; selecting an unsupported
model is handled by the existing sanitized provider-error path. Custom IDs are intentionally
not rejected simply because they are absent from a possibly stale discovery list.

## Actual verification

All automated default tests are offline. New coverage includes dynamic lists, custom IDs,
refresh, stale replies, aliases/default/custom endpoints, credential/origin isolation,
malformed/unavailable discovery responses, preserved conversation input and correct requested/
reported M4 identifiers across a model switch. Browser tests verify switching and continuing
a saved conversation after refresh, including public-settings serialization.

```text
YourMeow Python 3.13: 161 passed, 1 skipped in 3.76s
YourMeow Python 3.11: 161 passed, 1 skipped in 4.18s
Base optional-dependency environment: 23 passed, 30 skipped in 0.34s
NegoCat: 12 passed in 2.79s
Frontend: 40 passed across 6 test files
Offline browser: 9 passed (15.3s)
Existing live browser regressions: 2 passed (12.9s)
```

Ruff, Prettier, frontend type checking/production build and NegoCat pip checks passed.
The build contained 2406 modules, CSS 43.63kB and JS 474.22kB before gzip. Python wheels
were built/reinstalled locally for the current macOS environment; no sys.path workarounds.

### Live local test

Used the existing LM Studio server at `http://127.0.0.1:1234/v1` and a separate temporary
SQLite database/verification Studio on port 8010. No model server was started, restarted
or reconfigured. Both requested models were discovered from the real endpoint.

1. Selected `liquid/lfm2.5-1.2b` and sent a synthetic verification phrase.
2. Switched to `qwen/qwen3.5-9b` in that same conversation and asked for the phrase.
3. Qwen answered `mint cloud`; its recorded input included the original message.
4. M4 requested identifiers were respectively `liquid/lfm2.5-1.2b` and `qwen/qwen3.5-9b`;
   provider-reported identifiers were `lm_studio/liquid/lfm2.5-1.2b` and
   `lm_studio/qwen/qwen3.5-9b`.
5. Browser refresh retained the Qwen selection and restored history.
6. A nonexistent custom model produced a failed run with sanitized ConfigurationError and
   the actionable UI message to check availability/model settings. There was no fallback.
7. The synthetic verification session was deleted after inspection.

The local capture is [model-discovery.png](screenshots/model-discovery.png), under the
user-requested ignored screenshot directory. This checks model routing/context/recording,
not comparative response quality, grounding or general Qwen capability.

## Usage

Restart the Studio Python host after installing the updated local YourMeow wheel, refresh
the browser, then use **Settings → Available models → Apply preferences**. Keep the model
server running. A custom endpoint should use its OpenAI-compatible base URL, normally
`http://127.0.0.1:1234/v1`. Unsupported providers keep their existing identifier input;
discovery does not attempt to contact cloud providers.

Modified production files: Studio model routes/server, existing Settings/App/useStudio and
scoped settings CSS. Added backend/frontend/browser tests; documented the decision in the
living engineering lessons. NegoCat prompts/tools and runtime/provider orchestration were
left unchanged. Existing earlier staged/uncommitted work was preserved. Nothing was committed,
pushed, tagged, published or downloaded as a model.
