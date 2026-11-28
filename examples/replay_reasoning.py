"""Replay retained local model inputs only: no agents, runtimes, tool implementations or retries."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from yourmeow import AgentConfig, InferenceOptions, Message, ModelConfig
from yourmeow.backends.litellm import LiteLLMBackend
from yourmeow.inference.capabilities import CapabilityResolver
from yourmeow.inference.profiler import profile
from yourmeow.inference.replay import ReplayCase, replay_pairs, validate_cases
from yourmeow.sessions.policy import canonical


async def main(args):
    content = args.cases.read_bytes()
    cases = [ReplayCase.model_validate(row) for row in json.loads(content)]
    config = AgentConfig(
        name="Invocation replay",
        model=ModelConfig(
            provider=args.provider,
            name=args.model,
            base_url=args.base_url,
            temperature=0,
            max_tokens=4096,
            request_timeout=180,
        ),
    )
    from yourmeow.preferences.generator import requires_remote_acknowledgement

    if requires_remote_acknowledgement(config.model):
        raise ValueError("Replay evaluation permits local inference only")
    capabilities = await CapabilityResolver().resolve(config.model)
    if not capabilities.context_length:
        raise ValueError(
            "No loaded model context window is observable; keep the model resident and retry explicitly"
        )
    validate_cases(cases, config=config, context_window=capabilities.context_length)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "cases.json").write_bytes(content)
    (args.output / "manifest.json").write_text(
        canonical(
            {
                "schema_version": "1.0",
                "cases_sha256": hashlib.sha256(content).hexdigest(),
                "capabilities_before": capabilities.model_dump(mode="json"),
                "config": config.model_dump(mode="json"),
                "token_margin": 256,
                "input_count_basis": "same-model historical provider measurements plus stated drift margin; not exact preflight tokenizer accounting",
                "tools_executed": 0,
                "trajectory_advanced": False,
                "measured_requests": len(cases) * 2,
                "order": [
                    [c.id, mode]
                    for i, c in enumerate(cases)
                    for mode in (("off", "on") if i % 2 == 0 else ("on", "off"))
                ],
            }
        )
        + "\n"
    )
    backend = LiteLLMBackend(max_retries=0)
    try:
        warm = await profile(
            backend,
            config=config.model_copy(
                update={
                    "model": config.model.model_copy(
                        update={"inference": InferenceOptions(thinking="off")}
                    )
                }
            ),
            messages=[Message(role="user", content="Reply ready.")],
            include_response=True,
            memory=args.memory,
            label="excluded-warmup",
        )
        (args.output / "excluded-warmup.json").write_text(
            canonical(warm.model_dump(mode="json")) + "\n"
        )
        if warm.status != "completed" or warm.response is None or warm.response.completion_issue:
            raise ValueError("Excluded warmup failed; preserved, no measured requests started")

        async def save(result):
            data = result.model_dump(mode="json")
            (args.output / f"{result.case_id}-{result.thinking}.json").write_text(
                canonical(data) + "\n"
            )
            with (args.output / "results.jsonl").open("a") as file:
                file.write(canonical(data) + "\n")
            seconds = result.sample.metrics.values.get("end_to_end_seconds")
            print(
                result.case_id,
                result.thinking,
                result.outcome,
                round(seconds.value, 3) if seconds else "unavailable",
                flush=True,
            )

        await replay_pairs(
            backend,
            cases,
            config=config,
            context_window=capabilities.context_length,
            memory=args.memory,
            on_result=save,
        )
        after = await CapabilityResolver().resolve(config.model)
        (args.output / "capabilities-after.json").write_text(
            canonical(after.model_dump(mode="json")) + "\n"
        )
    finally:
        await backend.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--provider", default="lmstudio")
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    parser.add_argument("--memory", action="store_true")
    asyncio.run(main(parser.parse_args()))
