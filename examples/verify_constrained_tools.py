"""Opt-in local structural smoke tests. Synthetic tools only; no external actions or retries."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from time import monotonic
from typing import Literal

import httpx

from yourmeow import AgentConfig, InferenceOptions, ModelConfig, YourMeow
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.runtime import RuntimeConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.sessions import RecordingPolicy, SessionService
from yourmeow.sessions.export import export_session
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.tools import tool

EXECUTED = []


@tool
def inspect_values(
    label: str,
    count: int,
    price: float,
    target: float | None,
    amounts: list[float],
    state: Literal["known", "unknown"],
    note: str = "",
) -> dict:
    """Inspect supplied values without external actions. Unknown optional values must not be invented."""
    value = {
        "label": label,
        "count": count,
        "price": price,
        "target": target,
        "amounts": amounts,
        "state": state,
        "note": note,
    }
    EXECUTED.append({"tool": "inspect_values", "arguments": value})
    return value


@tool
def add_numbers(a: float, b: float) -> dict:
    """Add two established numbers. Wait for prior tool results before using their sums."""
    EXECUTED.append({"tool": "add_numbers", "arguments": {"a": a, "b": b}})
    return {"sum": a + b}


class Notebook(YourMeow):
    def get_tools(self):
        return (inspect_values, add_numbers)

    def get_system_prompt(self):
        return "You are a careful test assistant. Use only established values and real tool results. Ask if information is missing. Follow an explicit tool request; never invent results."


async def verify(args):
    args.output.mkdir(parents=True, exist_ok=False)
    db = Path(tempfile.mkdtemp(prefix="yourmeow-structured-")) / "verification.sqlite3"
    service = SessionService(SQLiteRepository(db))
    requests, rows = [], []
    original = httpx.AsyncClient.send
    case = ""

    async def capture(client, request, *a, **kw):
        if (
            request.url.host in ("127.0.0.1", "localhost")
            and request.url.port == 1234
            and request.method == "POST"
        ):
            requests.append({"case": case, "body": json.loads(request.content)})
        return await original(client, request, *a, **kw)

    httpx.AsyncClient.send = capture
    prompt = 'Use inspect_values with label "alpha", count 2, price 65.5, target unknown (null), amounts [65,75], state "known". Omit optional note. Then summarize the actual result.'
    specifications = [
        (f"types-{strategy}-{thinking}", strategy, thinking, [prompt], False)
        for thinking in ("off", "on")
        for strategy in ("native", "structured")
    ]
    specifications += [
        (
            "dependent-stream",
            "structured",
            "off",
            [
                "Use add_numbers to calculate 2+3 and 4+5. After both actual tool results arrive, use add_numbers again to add their returned sums. Then tell me the final total."
            ],
            True,
        ),
        (
            "history",
            "structured",
            "off",
            ["Hello. My reference word is maple.", "What reference word did I give you?"],
            True,
        ),
    ]
    try:
        for case, strategy, thinking, turns, streaming in specifications:
            handle = await service.create(
                "notebook", "Notebook", policy=RecordingPolicy(mode="full")
            )
            for index, text in enumerate(turns):
                EXECUTED.clear()
                model = ModelConfig(
                    provider="lmstudio",
                    name=args.model,
                    base_url=args.base_url,
                    tool_calling=strategy,
                    inference=InferenceOptions(thinking=thinking),
                    temperature=0,
                    max_tokens=4096,
                    request_timeout=180,
                )
                async with Notebook(
                    config=AgentConfig(name="Notebook", model=model),
                    backend=LiteLLMBackend(max_retries=0),
                    owns_backend=True,
                    runtime=LangGraphRuntime(
                        RuntimeConfig(
                            max_model_calls=6, max_tool_calls=10, max_execution_seconds=240
                        )
                    ),
                ) as agent:
                    started = monotonic()
                    execution = service.execution(handle, agent, text)
                    if streaming:
                        events = [e async for e in execution.stream()]
                        result = events[-1].result
                    else:
                        result = await execution.run()
                    row = {
                        "case": case,
                        "turn": index + 1,
                        "prompt": text,
                        "strategy": strategy,
                        "thinking": thinking,
                        "streaming": streaming,
                        "elapsed_seconds": monotonic() - started,
                        "result": result.model_dump(mode="json"),
                        "executed": list(EXECUTED),
                        "session_id": handle.session.id,
                    }
                    rows.append(row)
                    (args.output / "results.json").write_text(json.dumps(rows, indent=2))
                    (args.output / (case + "-session.json")).write_text(
                        json.dumps(
                            await export_session(service.repository, handle.session.id), indent=2
                        )
                    )
                    print(
                        json.dumps(
                            {
                                "case": case,
                                "turn": index + 1,
                                "status": result.status,
                                "model_calls": result.model_calls,
                                "tool_calls": result.tool_calls,
                                "response": result.response.content if result.response else None,
                                "elapsed_seconds": row["elapsed_seconds"],
                                "executed": row["executed"],
                            }
                        ),
                        flush=True,
                    )
    finally:
        httpx.AsyncClient.send = original
        (args.output / "requests.json").write_text(json.dumps(requests, indent=2))
        (args.output / "manifest.json").write_text(
            json.dumps(
                {
                    "synthetic_verification": True,
                    "database": str(db),
                    "model": args.model,
                    "method": "one sequential attempt per case, no silent retries",
                },
                indent=2,
            )
        )
        await service.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(verify(parser.parse_args()))
