# NegoCat voice and telephone negotiation proposal

Date: 2026-11-30  
Status: Proposed design; no voice integration or real calls implemented by this document.

## Recommendation

Add voice around the existing NegoCat runtime using **LiveKit Agents**, **ElevenLabs streaming text-to-speech**, and a replaceable speech-recognition provider. Start with browser voice simulations. After validating conversation quality, connect telephone calls through **LiveKit SIP and Twilio Elastic SIP Trunking**, or a compatible alternative carrier.

Keep Qwen through MLX Serve, Arch-Router, optional PlanCat, CacheCat, negotiation tools, private customer approval and YourMeow recording. Do not move the negotiation loop into a hosted voice platform or add a second tool executor.

This recommendation prioritizes reuse of the current agent and a path to customer monitoring and takeover. It is an architectural judgment based on documented capabilities, not a benchmark proving LiveKit is faster than the alternatives.

## Architecture

```mermaid
flowchart TD
    A[Browser microphone or provider telephone] <--> B[LiveKit audio transport]
    P[Telephone carrier / SIP] <--> B
    B --> C[Speech recognition and turn detection]
    C --> D[YourMeow voice adapter]
    D --> E[Existing NegoCat runtime]
    E --> F[Validated conversational output]
    F --> G[ElevenLabs streaming TTS]
    G --> B
    E <--> H[Private Studio brief and approval]
    D --> I[Existing session recording and inference metrics]
```

For browser tests, the browser connects directly to LiveKit; no carrier is needed. For phone calls, SIP connects the carrier to the same voice session.

### Ownership

| Layer | Responsibility |
|---|---|
| YourMeow | Generic voice adapter, cancellation and event correlation, speech-delivery records, existing runtime and recording |
| NegoCat | Negotiator prompt, customer brief, offers, permissions, private approval and acceptance policy |
| LiveKit | Audio transport, voice-session integration, turn/interruption handling and SIP connection |
| Speech-recognition provider | Transcription and supported end-of-turn signals |
| ElevenLabs | Synthesize approved response text into streamed speech |
| Telephone carrier | Telephone number, outbound/inbound connectivity and carrier call events |

Use optional dependencies and injected services so agents without voice retain current behavior. Exact module and adapter names should be selected during implementation after reviewing the installed package versions.

## Initial component choices

| Component | Proposed choice | Reason and qualification |
|---|---|---|
| Voice framework | LiveKit Agents | Browser and SIP paths, customizable inference hooks, customer participation path |
| STT | Evaluate Deepgram Flux first | Streaming conversational transcription with turn detection; paid/cloud service requiring approval and measurement |
| TTS | ElevenLabs Flash v2.5 initially | Streaming voice candidate; select voice through listening tests and measure actual end-to-end latency |
| Executor | Existing local Qwen through MLX Serve | Preserve current tools, structured output and approval behavior |
| Reasoning policy | Existing Arch-Router / explicit overrides | Do not introduce another reasoning policy during voice integration |
| Telephone connection | LiveKit SIP + Twilio Elastic SIP Trunking | Documented outbound-call path; verify account, number, geography and trunk configuration before choosing final carrier |

ElevenLabs' current documentation reports approximately 100 ms median server-side latency for Flash v2.5 under its stated conditions. This excludes network time, transcription, routing, Qwen inference and audio playback. It is not a promised NegoCat response time.

A local ASR endpoint and local Kokoro TTS are alternatives for a later controlled comparison. No new model downloads are part of this proposal. Running speech models alongside Qwen on the same Mac requires measurement of memory pressure and model residency.

## Integration rules

### One negotiation engine

The voice adapter passes completed representative utterances into the existing session/runtime boundary. YourMeow remains authoritative for model/tool history; NegoCat remains authoritative for negotiation state. LiveKit must not independently execute NegoCat tools or reconstruct authoritative protocol history from a spoken transcript.

LiveKit documents custom `llm_node` hooks and a LangGraph adapter. Our runtime has its own event and recording contracts, so this is a custom adapter task, not an assumption that the published LangGraph example can be plugged in unchanged.

### Speak only appropriate output

- Deliver reviewed acknowledgments and approved CacheCat replies as speech.
- Deliver the successful approval tool's deterministic hold message without extra inference.
- Deliver validated conversational responses from the executor.
- Never speak raw action JSON, hidden reasoning, internal tool results or provisional text accompanying tool calls.

Initially validate the complete structured conversational action before speaking it. Audio can stream once the text is approved. Any future incremental text release needs a separate correctness design; UI token streaming alone does not authorize speech playback.

### Interruptions and corrections

When the representative interrupts, stop queued audio, propagate cancellation to the active agent execution where appropriate, and discard late events using request IDs. Do not automatically retry a cancelled tool or assume a completed tool's state change was rolled back.

Record generated text separately from the text actually played. Preserve the full execution trace while maintaining a spoken-conversation view that does not pretend interrupted text was heard. LiveKit's own history truncation does not automatically update YourMeow's history; the adapter must reconcile delivery explicitly.

### Private approval

Keep approval in Studio, outside the representative's audio channel. Tie approval to an immutable snapshot of specific offer terms; changed terms require renewed approval. Add a bounded customer-wait policy and a takeover option.

The current acceptance confirmation explicitly authorizes simulation only. Real acceptance requires a separate, explicitly authorized workflow. Do not turn simulation approval into a real agreement merely by connecting a phone.

### IVR and holds

Support keypad tones, hold music, silence, transfers, disconnects and representative re-entry. A hold request is not the same as an indefinitely abandoned call. Do not repeatedly generate filler during long holds or treat music/automated announcements as new negotiation instructions.

Verify outgoing DTMF in the chosen SIP integration before provider pilots. Twilio bidirectional Media Streams do not support outbound DTMF through their media WebSocket, so that alternative needs separate call control. ConversationRelay exposes a `sendDigits` message; these products should not be treated as interchangeable.

## Delivery sequence

1. **Browser voice simulation:** microphone input and synthesized responses using the existing brief and private approval controls. Test with a human playing the representative.
2. **Controlled telephone test:** call a number we control; verify interruptions, corrections, cancellation, disconnects and playback accounting.
3. **IVR and hold test:** navigate a test menu, send digits, wait through hold audio and resume without losing context.
4. **Supervised provider pilot:** customer can monitor and take over; approval/account-change authority remains explicitly bounded.
5. **Real acceptance workflow:** only after separate authorization design and successful pilot review.

Do not start with unsupervised provider negotiation or bulk calling.

## Latency and verification

The reported Studio example took about 64 seconds for a negotiation turn. A voice framework or fast TTS cannot erase executor latency. The recently implemented tool-supplied approval reply removes one avoidable synthesis invocation; other model/tool delays remain to be measured.

Measure each boundary with the existing profiling and recording infrastructure:

- End of representative speech to committed transcript.
- Transcript to first reviewed acknowledgment.
- Router, planner if enabled, model and tool durations.
- Approved response to first synthesized audio and first played audio.
- End of speech to first substantive spoken answer.
- Cancellation latency, dropped late events, interrupted text and memory pressure.

Use representative greetings, holds, incomplete offers, conflicting terms, corrections, approval and interruption scenarios. Verify speech recognition of prices, zero fees, negation and contract durations. Repeat uncertain financial details before approval; do not silently coerce a doubtful transcript into confirmed terms.

No latency target is claimed achieved by this proposal. Set acceptance thresholds after browser measurements, with separate limits for immediate acknowledgments and substantive answers.

## Alternatives and trade-offs

| Alternative | When to prefer it | Trade-off for this project |
|---|---|---|
| Pipecat + carrier | A modular Python audio pipeline with custom processors is the priority | Another viable adapter target; compare implementation complexity before committing |
| Twilio ConversationRelay | Fastest managed text-to-phone prototype | Managed STT/TTS and per-minute service costs; less direct speech-stack control |
| ElevenLabs Speech Engine | Managed speech interaction around our existing custom agent | Worth a small comparison if we want ElevenLabs to own more than TTS; avoid overlapping voice orchestration responsibilities |
| Vapi or Retell custom-agent integration | Managed operational setup is more valuable than framework control | Requires a public authenticated adapter and evaluation of platform behavior, costs and data handling |

Recommended initial use of ElevenLabs is TTS only. Speech Engine is a separate architecture option, not an additional layer to stack on automatically.

## Deployment, privacy and authorization

Keep inference servers on private/local interfaces. A local worker can connect to hosted media infrastructure; never expose MLX Serve directly just to make the integration reachable. Authenticate customer controls and call events, isolate sessions, and maintain recording consent and retention policies.

Cloud STT receives representative audio; ElevenLabs TTS receives the text selected for synthesis. The carrier and media provider also handle call data. Local Qwen inference therefore does not mean the entire call remains local. Raw audio recording needs an explicit policy separate from existing text recording.

Before real calls, check destination-specific artificial-voice, identification and recording requirements, and provider account authorization procedures. The FCC treats AI-generated voices as artificial voices under its rules; the exact requirements depend on the destination and call circumstances. Do not fabricate identity or account-verification answers.

## Open decisions before implementation

- Hosted LiveKit versus self-hosting; self-hosted SIP requires public signaling/media connectivity.
- Approval to use paid STT/TTS/media and telephone services, plus a test spending limit.
- ElevenLabs voice, account/plan and API credentials.
- Carrier, telephone number, destination geography and IVR requirements.
- Customer monitoring/takeover interface and approval wait behavior.
- Text and audio retention, deployment location and availability expectations.

## Official references

- [LiveKit outbound SIP calls](https://docs.livekit.io/telephony/making-calls/outbound-calls/)
- [LiveKit custom pipeline nodes](https://docs.livekit.io/agents/logic/nodes/)
- [LiveKit LangGraph integration](https://docs.livekit.io/agents/models/llm/langchain/)
- [LiveKit turn and interruption handling](https://docs.livekit.io/agents/logic/turns/)
- [LiveKit self-hosted SIP](https://docs.livekit.io/transport/self-hosting/sip-server/)
- [ElevenLabs streaming TTS](https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/streaming)
- [ElevenLabs latency measurement methodology](https://elevenlabs.io/docs/eleven-api/concepts/latency-methodology)
- [ElevenLabs custom-brain/Twilio integration](https://elevenlabs.io/docs/eleven-agents/phone-numbers/twilio-integration/custom-llm-integration)
- [Deepgram Flux](https://developers.deepgram.com/docs/flux/quickstart)
- [Pipecat Twilio integration](https://docs.pipecat.ai/pipecat/telephony/twilio-websockets)
- [Pipecat local Kokoro](https://docs.pipecat.ai/api-reference/server/services/tts/kokoro)
- [Twilio ConversationRelay](https://www.twilio.com/docs/voice/conversationrelay)
- [Twilio ConversationRelay WebSocket messages](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages)
- [Twilio Media Streams limitations](https://www.twilio.com/docs/voice/media-streams)
- [Twilio ConversationRelay pricing](https://www.twilio.com/en-us/products/conversational-ai/pricing)
- [Vapi custom server integration](https://docs.vapi.ai/customization/custom-llm/fine-tuned-openai-models)
- [Retell custom LLM WebSocket](https://docs.retellai.com/api-references/llm-websocket)
- [FCC artificial-voice ruling](https://docs.fcc.gov/public/attachments/FCC-24-17A1.pdf)

References were consulted for the preceding research discussion. Provider capabilities, availability and prices must be rechecked when implementation begins. No comparative live voice or telephone benchmark has been performed.
