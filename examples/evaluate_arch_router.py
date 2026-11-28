"""Small local model-only routing check. No executor, tools, retries or model loading."""

import argparse
import asyncio
import json
from pathlib import Path

import httpx

from yourmeow import Message, ModelConfig
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.inference import ProfilingBackend
from yourmeow.planning import ReasoningRouter, RouterConfig


async def evaluate(args):
    args.output.mkdir(parents=True, exist_ok=False)
    fixtures = json.loads(args.cases.read_text())
    (args.output / "cases.json").write_text(json.dumps(fixtures, indent=2))
    backend = LiteLLMBackend(max_retries=0)
    router = ReasoningRouter(ProfilingBackend(backend))
    config = RouterConfig(
        enabled=True,
        route_format="named_routes",
        timeout_seconds=30,
        model=ModelConfig(
            provider="lmstudio",
            name=args.model,
            base_url=args.base_url,
            temperature=0,
            max_tokens=32,
            request_timeout=30,
        ),
    )
    rows = []
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
            metadata = await client.get(args.base_url.removesuffix("/v1") + "/api/v1/models")
            metadata.raise_for_status()
        (args.output / "server-models.json").write_text(json.dumps(metadata.json(), indent=2))
        for case in fixtures["cases"]:
            messages = [Message(**m) for m in case["history"]] + [
                Message(role="user", content=case["request"])
            ]
            trace = await router.route(config, messages)
            row = {
                "case": case["id"],
                "expected_thinking": case["expected_thinking"],
                "trace": trace.model_dump(mode="json"),
            }
            rows.append(row)
            (args.output / "results.json").write_text(json.dumps(rows, indent=2))
            print(
                json.dumps(
                    {
                        "case": case["id"],
                        "route": trace.selected_route,
                        "decision": trace.decision.model_dump() if trace.decision else None,
                        "fallback": trace.fallback_reason,
                        "seconds": trace.duration_seconds,
                    }
                ),
                flush=True,
            )
    finally:
        await backend.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "docs/examples/arch-router/routing-cases-v1.json",
    )
    parser.add_argument("--model", default="arch-router-1.5b.gguf")
    parser.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    asyncio.run(evaluate(parser.parse_args()))
