"""Finite, model-only local benchmark; explicit output folder, no downloads or server changes."""

import argparse
import asyncio
import json
from pathlib import Path

from yourmeow import AgentConfig, InferenceOptions, Message, ModelConfig, ToolDefinition
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.inference.benchmark import BenchmarkCase, run_benchmark
from yourmeow.preferences.generator import requires_remote_acknowledgement
from yourmeow.sessions.policy import canonical


async def main(args: argparse.Namespace) -> None:
    model = ModelConfig(
        provider=args.provider,
        name=args.model,
        base_url=args.base_url,
        temperature=0,
        max_tokens=args.max_tokens,
        request_timeout=args.timeout,
        inference=InferenceOptions(thinking=args.thinking) if args.thinking else None,
    )
    if requires_remote_acknowledgement(model):
        raise ValueError("This local benchmark does not authorize non-local inference")
    definitions = (
        json.loads(args.cases.read_text())
        if args.cases
        else [
            {
                "name": "short",
                "messages": [{"role": "user", "content": "Reply with the single word ready."}],
            },
        ]
    )
    cases = [
        BenchmarkCase(
            name=row["name"],
            config=AgentConfig(name="Benchmark", model=model),
            messages=tuple(Message.model_validate(m) for m in row["messages"]),
            tools=tuple(ToolDefinition.model_validate(t) for t in row.get("tools", [])),
            streaming=row.get("streaming", False),
        )
        for row in definitions
    ]
    args.output.mkdir(parents=True, exist_ok=False)
    backend = LiteLLMBackend(max_retries=0)

    async def save(sample, warmup):
        data = sample.model_dump(mode="json")
        data["warmup"] = warmup
        with (args.output / "samples.jsonl").open("a") as file:
            file.write(canonical(data) + "\n")
        print(sample.label, "warmup" if warmup else "measured", sample.status, flush=True)

    try:
        results = await run_benchmark(
            backend,
            cases,
            warmups=args.warmups,
            repeats=args.repeats,
            concurrency=args.concurrency,
            memory=args.memory,
            process_ids=tuple(args.process_id),
            include_response=args.include_response,
            on_sample=save,
        )
        (args.output / "results.json").write_text(canonical(results) + "\n")
    finally:
        await backend.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="lmstudio")
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    parser.add_argument("--thinking", choices=["on", "off"])
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--process-id", type=int, action="append", default=[])
    parser.add_argument(
        "--include-response",
        action="store_true",
        help="Explicitly retain normalized outputs in local benchmark artifacts",
    )
    asyncio.run(main(parser.parse_args()))
