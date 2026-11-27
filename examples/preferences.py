"""Compare an exact recorded invocation without Studio or executing tools.

Real generation is opt-in via --provider/--model. --mock is an explicitly synthetic fixture.
Interactive choices are human annotations; scripted --selection requires --synthetic.
"""

import argparse
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from yourmeow import AgentResponse, MockBackend, ModelConfig
from yourmeow.preferences import PreferenceService
from yourmeow.preferences.export import export_dataset
from yourmeow.preferences.generator import requires_remote_acknowledgement
from yourmeow.preferences.sqlite import SQLitePreferenceRepository
from yourmeow.sessions.sqlite import SQLiteRepository


async def main(args: argparse.Namespace) -> None:
    source = SQLiteRepository(args.session_db)
    service = PreferenceService(SQLitePreferenceRepository(source), sources=source)
    await service.start()
    try:
        session, run, _ = await service.source(args.invocation_id)
        model_a = ModelConfig.model_validate(run.model_config_snapshot)
        model_b = model_a.model_copy(update={"temperature": args.temperature})
        if args.provider or args.model:
            if not args.provider or not args.model:
                raise ValueError("Supply both --provider and --model")
            model_b = ModelConfig(
                provider=args.provider,
                name=args.model,
                base_url=args.base_url,
                temperature=args.temperature,
                request_timeout=120,
            )
        if args.mock:
            model_a = ModelConfig(provider="mock", name="fixture-a")
            model_b = ModelConfig(provider="mock", name="fixture-b", temperature=args.temperature)
        if (
            not args.mock
            and not args.allow_cloud
            and (
                requires_remote_acknowledgement(model_b)
                or (not args.original and requires_remote_acknowledgement(model_a))
            )
        ):
            raise ValueError("Explicit --allow-cloud is required for non-local inference")
        dataset = await service.create_dataset(
            args.name, agent_filter=session.agent_id, synthetic=args.synthetic or args.mock
        )
        example = await service.create_from_invocation(dataset.id, args.invocation_id)
        comparison = await service.create_comparison(
            example.id, model_a, model_b, original_a=args.original
        )
        fixture_count = 0

        @asynccontextmanager
        async def backend(agent_id, config):
            nonlocal fixture_count
            if args.mock:
                fixture_count += 1
                content = f"Explicit synthetic response fixture {fixture_count}."

                class Fixture(MockBackend):
                    async def run(self, **kwargs):
                        return AgentResponse(content=content)

                connector = Fixture()
            else:
                from yourmeow.backends.litellm import LiteLLMBackend

                connector = LiteLLMBackend(max_retries=0)
            try:
                yield connector
            finally:
                await connector.aclose()

        await service.generate(comparison.id, backend, allow_remote=args.allow_cloud)
        comparison = await service.required("preference_comparisons", comparison.id)
        print(
            f"Dataset: {dataset.id}\nComparison: {comparison.id}\nSynthetic verification: {dataset.synthetic}"
        )
        for position, identifier in zip(("A", "B"), comparison.display_order, strict=True):
            candidate = await service.required("preference_candidates", identifier)
            print(f"\nCandidate {position} · {candidate.status}")
            if candidate.response:
                print(candidate.response.content)
                for call in candidate.response.tool_calls:
                    print("PROPOSED TOOL — NOT EXECUTED: " + call.model_dump_json())
            if candidate.error:
                print("Error category: " + candidate.error)
        choice = (
            args.selection
            or input("\nYour decision (A/B/tie/neither/skip; blank leaves unlabeled): ").strip()
        )
        if choice:
            outcome = "preferred" if choice in ("A", "B") else choice
            if outcome not in ("preferred", "tie", "neither", "skip"):
                raise ValueError("Choose A, B, tie, neither, or skip")
            chosen = (
                comparison.display_order[0 if choice == "A" else 1]
                if outcome == "preferred"
                else None
            )
            reason = (
                "Synthetic CLI verification selection; not a genuine human judgment."
                if args.selection
                else input("Optional reason: ").strip() or None
            )
            label = await service.label(
                comparison.id,
                outcome=outcome,
                chosen_candidate_id=chosen,
                reason=reason,
                label_source="human",
            )
            print(
                f"Saved label {label.id} revision {label.revision}; chosen ID: {label.chosen_candidate_id}"
            )
        for format in ("native", "dpo"):
            exported = await export_dataset(
                service, dataset.id, format=format, include_synthetic=args.include_synthetic
            )
            print(format + ": " + json.dumps(exported["statistics"]))
            if args.output:
                args.output.mkdir(parents=True, exist_ok=True)
                (args.output / f"{dataset.id}-{format}.jsonl").write_text(exported["jsonl"])
    finally:
        await service.aclose()


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--session-db", type=Path, required=True)
    command.add_argument("--invocation-id", required=True)
    command.add_argument("--name", default="Invocation preferences")
    command.add_argument("--provider")
    command.add_argument("--model")
    command.add_argument("--base-url")
    command.add_argument("--temperature", type=float, default=0.7)
    command.add_argument("--original", action="store_true")
    command.add_argument("--mock", action="store_true")
    command.add_argument("--allow-cloud", action="store_true")
    command.add_argument("--synthetic", action="store_true")
    command.add_argument("--selection", choices=("A", "B", "tie", "neither", "skip"))
    command.add_argument(
        "--include-synthetic",
        action="store_true",
        help="Verification exports only; not genuine human training data",
    )
    command.add_argument("--output", type=Path)
    return command


if __name__ == "__main__":
    command = parser()
    arguments = command.parse_args()
    if arguments.selection and not (arguments.synthetic or arguments.mock):
        command.error("Scripted selections require --synthetic or --mock")
    try:
        asyncio.run(main(arguments))
    except KeyboardInterrupt:
        print("\nCancelled.")
