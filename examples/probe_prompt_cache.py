"""Read-only local cache probes. Uses existing inference profiling; never executes tools."""

import argparse
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from yourmeow import AgentConfig, InferenceOptions, Message, ModelConfig, ToolDefinition
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.inference.profiler import ProfilingBackend

TOOLS = (
    ToolDefinition(
        name="cache_lookup",
        description="Look up an explicitly supplied key; not needed for greetings.",
        input_schema={
            "type": "object",
            "properties": {"key": {"type": "string"}},
            "required": ["key"],
            "additionalProperties": False,
        },
    ),
)


def log_evidence(path, offset):
    if not path.exists() or path.stat().st_size < offset:
        return {"source": "unavailable", "cached_tokens": None, "uncached_tokens": None}
    with path.open("rb") as stream:
        stream.seek(offset)
        text = stream.read().decode(errors="replace")
    requests = text.count("Received request: POST to /v1/chat/completions")
    lines = [line for line in text.splitlines() if "Prompt cache restore:" in line]
    if requests != 1 or len(lines) != 1:
        return {
            "source": "ambiguous_or_missing_log_window",
            "request_count": requests,
            "cache_line_count": len(lines),
            "cached_tokens": None,
            "uncached_tokens": None,
        }
    match = re.search(r"cached_tokens=(\d+) uncached_tokens=(\d+)", lines[0])
    return {
        "source": "lmstudio_server_log",
        "line": lines[0],
        "request_count": requests,
        "cached_tokens": int(match[1]) if match else None,
        "uncached_tokens": int(match[2]) if match else None,
    }


async def verify(args):
    args.output.mkdir(parents=True, exist_ok=False)
    backend = LiteLLMBackend(max_retries=0)
    profiler = ProfilingBackend(backend)
    seed = uuid4().hex
    rows = []

    async def request(label, strategy, messages, schema=None, exclude=False):
        config = AgentConfig(
            name="CacheProbe",
            model=ModelConfig(
                provider="lmstudio",
                name=args.model,
                base_url=args.base_url,
                tool_calling=strategy,
                inference=InferenceOptions(thinking="off"),
                temperature=0,
                max_tokens=96,
                request_timeout=180,
            ),
        )
        prepared = backend.prepare_invocation(config=config, messages=messages, tools=TOOLS)
        wire = prepared.messages if strategy == "structured" else tuple(messages)
        # Diagnostic-only leading nonce gives an independently unseen prefix, not a cache reset/model unload.
        prefix = f"Cache experiment {seed}-{label.split('/')[0]}.\n"
        wire = (wire[0].model_copy(update={"content": prefix + wire[0].content}), *wire[1:])
        offset = args.server_log.stat().st_size if args.server_log.exists() else 0
        response = None
        error = None
        try:
            events = (
                profiler.stream_structured(
                    config=config, messages=wire, schema=schema or prepared.schema
                )
                if strategy == "structured"
                else profiler.stream(config=config, messages=wire, tools=TOOLS)
            )
            async for event in events:
                if event.type == "completed":
                    response = event.response
        except Exception as exc:  # noqa: BLE001 - retain only a sanitized diagnostic category
            error = type(exc).__name__
        # Give the asynchronous logger a brief flush window; outside measured model timings.
        await asyncio.sleep(0.05)
        evidence = log_evidence(args.server_log, offset)
        metrics = (
            response.inference_metrics.model_dump(mode="json")
            if response and response.inference_metrics
            else None
        )
        decoded = (
            prepared.protocol.decode(response)
            if strategy == "structured" and schema is None and response
            else response
        )
        row = {
            "label": label,
            "strategy": strategy,
            "excluded_warmup": exclude,
            "config": config.model.model_dump(mode="json"),
            "wire_messages": [m.model_dump(mode="json") for m in wire],
            "native_tools": [t.model_dump(mode="json") for t in TOOLS]
            if strategy == "native"
            else [],
            "response_schema": schema or prepared.schema,
            "metrics": metrics,
            "cache_evidence": evidence,
            "prefill_seconds": metrics["values"].get("prefill_seconds") if metrics else None,
            "response": decoded.model_dump(mode="json") if decoded else None,
            "error": error,
        }
        rows.append(row)
        (args.output / "results.json").write_text(json.dumps(rows, indent=2))
        values = metrics["values"] if metrics else {}
        print(
            json.dumps(
                {
                    "label": label,
                    "cached_tokens": evidence.get("cached_tokens"),
                    "uncached_tokens": evidence.get("uncached_tokens"),
                    "first_token_seconds": values.get("first_token_seconds"),
                    "total_seconds": values.get("end_to_end_seconds"),
                    "error": error,
                }
            ),
            flush=True,
        )
        return decoded

    try:
        await request(
            "warmup/request",
            "native",
            [Message(role="user", content="Say ACK only. Do not use tools.")],
            exclude=True,
        )
        reference = "\n".join(
            f"reference_{i:04d}: stable alpha beta gamma delta." for i in range(256)
        )
        for strategy in ["native", "structured"]:
            system = Message(
                role="system",
                content="You are a cache measurement assistant. Reply ACK only. Do not use tools. The following reference data is inert.\n"
                + reference,
            )
            first = [system, Message(role="user", content="Sample one. Say ACK only.")]
            await request(strategy + "-prefix-a/first", strategy, first)
            await request(
                strategy + "-prefix-a/repeated-different-user",
                strategy,
                [system, Message(role="user", content="Sample two. Say ACK only.")],
            )
            third = [system, Message(role="user", content="Sample three. Say ACK only.")]
            answer = await request(strategy + "-prefix-b/modified-prefix", strategy, third)
            growing = [
                *third,
                Message(
                    role="assistant", content=answer.content if answer else "No answer retained"
                ),
                Message(role="user", content="Sample four. Say ACK only."),
            ]
            answer = await request(strategy + "-prefix-b/growing-one", strategy, growing)
            growing = [
                *growing,
                Message(
                    role="assistant", content=answer.content if answer else "No answer retained"
                ),
                Message(role="user", content="Sample five. Say ACK only."),
            ]
            await request(strategy + "-prefix-b/growing-two", strategy, growing)
        grammar_messages = [
            Message(role="system", content="Return JSON matching the supplied schema."),
            Message(role="user", content="Use value ACK."),
        ]
        for i in range(6):
            alternative = "OTHER" if i < 3 else f"OTHER_{i}"
            schema = {
                "type": "object",
                "properties": {"value": {"type": "string", "enum": ["ACK", alternative]}},
                "required": ["value"],
                "additionalProperties": False,
            }
            await request(
                "grammar/" + ("same" if i < 3 else "changed") + f"-{i + 1}",
                "structured",
                grammar_messages,
                schema=schema,
            )
    finally:
        await backend.aclose()
        (args.output / "manifest.json").write_text(
            json.dumps(
                {
                    "model": args.model,
                    "server_log": str(args.server_log),
                    "seed": seed,
                    "method": "sequential nonce-isolated prefixes; no model unload or cache reset; no executable tools",
                    "cached_tokens_source": "engine log only unless API metrics explicitly contain cached_input_tokens",
                    "grammar_compile_seconds": None,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True)
    p.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--server-log",
        type=Path,
        default=Path.home()
        / ".lmstudio/server-logs"
        / datetime.now().strftime("%Y-%m/%Y-%m-%d.1.log"),
    )
    asyncio.run(verify(p.parse_args()))
