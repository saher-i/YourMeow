"""Opt-in structured streaming edge checks. No tool side effects or silent retries."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from time import monotonic

from examples.verify_constrained_tools import EXECUTED, Notebook
from yourmeow import AgentConfig, InferenceOptions, ModelConfig
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.runtime import RuntimeConfig
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.sessions import RecordingPolicy, SessionService
from yourmeow.sessions.export import export_session
from yourmeow.sessions.sqlite import SQLiteRepository


async def verify(args):
    import litellm

    args.output.mkdir(parents=True, exist_ok=False)
    database = Path(tempfile.mkdtemp(prefix="structured-edges-")) / "verification.sqlite3"
    service = SessionService(SQLiteRepository(database))
    rows = []
    try:
        for name, thinking, budget, text in [
            ("greeting-on", "on", 4096, "Hello!"),
            (
                "truncated-off",
                "off",
                8,
                "Use add_numbers to add 2 and 3. Then explain the actual result.",
            ),
            (
                "cancel-off",
                "off",
                4096,
                "Use add_numbers to add 2 and 3. Then explain the actual result.",
            ),
        ]:
            handle = await service.create(
                "notebook", "Notebook", policy=RecordingPolicy(mode="full")
            )
            model = ModelConfig(
                provider="lmstudio",
                name=args.model,
                base_url=args.base_url,
                tool_calling="structured",
                inference=InferenceOptions(thinking=thinking),
                temperature=0,
                max_tokens=budget,
                request_timeout=180,
            )
            EXECUTED.clear()
            opened = asyncio.Event()
            closed = []
            original = litellm.acompletion

            async def intercepted(
                _original=original, _name=name, _opened=opened, _closed=closed, **params
            ):
                stream = await _original(**params)
                if _name != "cancel-off" or not params.get("stream"):
                    return stream

                class Proxy:
                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        return await stream.__anext__()

                    async def aclose(self):
                        try:
                            await stream.aclose()
                        finally:
                            _closed.append(True)

                _opened.set()
                return Proxy()

            litellm.acompletion = intercepted
            started = monotonic()
            try:
                async with Notebook(
                    config=AgentConfig(name="Notebook", model=model),
                    backend=LiteLLMBackend(max_retries=0),
                    owns_backend=True,
                    runtime=LangGraphRuntime(RuntimeConfig(max_execution_seconds=240)),
                ) as agent:
                    execution = service.execution(handle, agent, text)

                    async def consume(execution=execution):
                        return [e async for e in execution.stream()]

                    task = asyncio.create_task(consume())
                    if name == "cancel-off":
                        await asyncio.wait_for(opened.wait(), timeout=60)
                        await asyncio.sleep(0.1)
                        task.cancel()
                    try:
                        events = await task
                        result = events[-1].result
                        status = result.status
                    except asyncio.CancelledError:
                        result = None
                        status = "cancelled"
                    rows.append(
                        {
                            "case": name,
                            "status": status,
                            "thinking": thinking,
                            "max_tokens": budget,
                            "elapsed_seconds": monotonic() - started,
                            "executed": list(EXECUTED),
                            "provider_stream_opened": opened.is_set(),
                            "provider_stream_closed": bool(closed),
                            "result": result.model_dump(mode="json") if result else None,
                        }
                    )
                    export = await export_session(service.repository, handle.session.id)
                    (args.output / (name + "-session.json")).write_text(
                        json.dumps(export, indent=2)
                    )
                    (args.output / "results.json").write_text(json.dumps(rows, indent=2))
                    print(
                        json.dumps({k: v for k, v in rows[-1].items() if k != "result"}), flush=True
                    )
            finally:
                litellm.acompletion = original
    finally:
        (args.output / "manifest.json").write_text(
            json.dumps({"synthetic_verification": True, "database": str(database)}, indent=2)
        )
        await service.aclose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True)
    p.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    p.add_argument("--output", type=Path, required=True)
    asyncio.run(verify(p.parse_args()))
