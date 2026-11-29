"""Preference collection independent of transport, provider SDKs and graph orchestration."""

import asyncio
import logging
import os
import secrets
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager

from pydantic import SecretStr

from ..core.config import ModelConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import Message, ToolDefinition
from ..sessions.models import now
from ..sessions.policy import RecordingPolicy
from ..sessions.repository import SessionBusy, SessionRepository, StorageError
from .generator import (
    CandidateGenerator,
    RemoteInferenceConsentRequired,
    context_fingerprint,
    requires_remote_acknowledgement,
    validate_context,
)
from .models import (
    CandidateResponse,
    Outcome,
    PreferenceComparison,
    PreferenceDataset,
    PreferenceExample,
    PreferenceLabel,
    QualityTag,
)
from .repository import PreferenceRepository

BackendFactory = Callable[[str, ModelConfig], AbstractAsyncContextManager[ExecutionBackend]]


async def collect(
    repository: PreferenceRepository, table: str, parent_id: str | None = None
) -> list:
    rows, offset = [], 0
    while batch := await repository.list(table, parent_id=parent_id, limit=1000, offset=offset):
        rows.extend(batch)
        offset += len(batch)
    return rows


class PreferenceService:
    def __init__(
        self,
        repository: PreferenceRepository,
        *,
        sources: SessionRepository | None = None,
        generator: CandidateGenerator | None = None,
    ) -> None:
        self.repository = repository
        self.sources = sources
        self.generator = generator or CandidateGenerator()
        self.tasks: dict[str, asyncio.Task] = {}
        self.running: dict[str, asyncio.Task] = {}
        self.generation_errors: dict[str, str] = {}
        self.started = False
        self._start_lock = asyncio.Lock()
        self._policies: dict[str, RecordingPolicy] = {}
        self._credentials: dict[str, ModelConfig] = {}
        self._secrets: list[SecretStr] = []
        self.resolve_model: Callable[[str, ModelConfig], ModelConfig] | None = None

    def protect_secret(self, value: SecretStr | None) -> None:
        if value is not None and value.get_secret_value() and value not in self._secrets:
            self._secrets.append(value)

    async def start(self) -> None:
        async with self._start_lock:
            if self.started:
                return
            await self.repository.open()
            self.started = True
            # An abandoned generation is historical, never automatically resumed.
            for comparison in await collect(self.repository, "preference_comparisons"):
                if comparison.status == "generating":
                    await self._cancel_pending(comparison.id, error="process_interrupted")

    async def aclose(self) -> None:
        jobs = set(self.tasks.values()) | set(self.running.values())
        jobs.discard(asyncio.current_task())
        for task in jobs:
            task.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await self.repository.aclose()
        self.started = False
        self._credentials.clear()

    async def required(self, table: str, identifier: str):
        record = await self.repository.get(table, identifier)
        if record is None:
            raise StorageError("Preference record no longer exists")
        return record

    def _policy(self, dataset: PreferenceDataset) -> RecordingPolicy:
        policy = self._policies.get(dataset.id, dataset.policy)
        secrets_values = (
            *policy.secrets,
            *self._secrets,
            *(
                SecretStr(v)
                for k, v in os.environ.items()
                if v and k.endswith(("_API_KEY", "_API_TOKEN"))
            ),
        )
        return policy.model_copy(update={"secrets": secrets_values})

    async def create_dataset(
        self,
        name: str,
        *,
        description: str = "",
        agent_filter: str | None = None,
        policy: RecordingPolicy | None = None,
        synthetic: bool = False,
    ) -> PreferenceDataset:
        await self.start()
        policy = policy or RecordingPolicy(mode="full")
        if policy.mode != "full":
            raise ValueError("Preference collection requires explicit full-content recording")
        dataset = PreferenceDataset(
            name=name,
            description=description,
            agent_filter=agent_filter,
            policy=policy,
            synthetic=synthetic,
        )
        data, _ = self._policy(dataset).clean(dataset.model_dump(mode="json"))
        clean = PreferenceDataset.model_validate(data)
        self._policies[clean.id] = policy
        await self.repository.save(clean)
        return clean

    async def update_dataset(
        self, identifier: str, *, name: str, description: str
    ) -> PreferenceDataset:
        dataset = await self.required("preference_datasets", identifier)
        dataset.name = name
        dataset.description = description
        dataset.updated_at = now()
        data, _ = self._policy(dataset).clean(dataset.model_dump(mode="json"))
        updated = PreferenceDataset.model_validate(data)
        await self.repository.save(updated)
        return updated

    async def source(self, invocation_id: str) -> tuple:
        if self.sources is None:
            raise ValueError("Configure the M4 source repository")
        invocation = await self.sources.get("model_invocations", invocation_id)
        if invocation is None:
            raise ValueError("Recorded model invocation not found")
        run = await self.sources.get("runs", invocation.run_id)
        session = await self.sources.get("sessions", run.session_id) if run else None
        if (
            not session
            or session.recording_mode != "full"
            or not session.restorable
            or session.content_redacted
        ):
            raise ValueError(
                "This source lacks exact full, unredacted context; use an eligible full-recording invocation"
            )
        if (
            run.status != "completed"
            or run.recording_status != "complete"
            or invocation.status != "completed"
        ):
            raise ValueError(
                "Incomplete or unsuccessful recording cannot supply an exact comparison"
            )
        if invocation.messages is None or invocation.tool_definitions is None:
            raise ValueError("Recorded input messages or tool definitions are missing")
        validate_context(invocation.messages, invocation.tool_definitions)
        return session, run, invocation

    async def create_from_invocation(
        self, dataset_id: str, invocation_id: str
    ) -> PreferenceExample:
        session, run, invocation = await self.source(invocation_id)
        source_policy = RecordingPolicy.model_validate(session.policy)
        return await self._create_example(
            dataset_id,
            agent_id=session.agent_id,
            agent_name=session.agent_name,
            agent_version=run.agent_version,
            messages=invocation.messages,
            tools=invocation.tool_definitions,
            source_data={
                "source": "recorded",
                "source_session_id": session.id,
                "source_turn_id": run.turn_id,
                "source_run_id": run.id,
                "source_invocation_id": invocation.id,
            },
            source_policy=source_policy,
            response_schema=invocation.response_schema,
        )

    async def create_custom(
        self,
        dataset_id: str,
        *,
        agent_id: str,
        agent_name: str,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition] = (),
        agent_version: str = "0.1.0",
    ) -> PreferenceExample:
        return await self._create_example(
            dataset_id,
            agent_id=agent_id,
            agent_name=agent_name,
            messages=messages,
            tools=tools,
            agent_version=agent_version,
        )

    async def _create_example(
        self,
        dataset_id: str,
        *,
        agent_id: str,
        agent_name: str,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition] = (),
        agent_version: str = "0.1.0",
        source_data: dict | None = None,
        source_policy: RecordingPolicy | None = None,
        response_schema: dict | None = None,
    ) -> PreferenceExample:
        await self.start()
        dataset = await self.required("preference_datasets", dataset_id)
        if dataset.agent_filter and dataset.agent_filter != agent_id:
            raise ValueError("This dataset is restricted to another registered agent")
        policy = self._policy(dataset)
        if source_policy:
            policy = policy.model_copy(
                update={
                    "sensitive_fields": tuple(
                        set(policy.sensitive_fields + source_policy.sensitive_fields)
                    ),
                    "patterns": tuple(set(policy.patterns + source_policy.patterns)),
                }
            )
        messages = tuple(m.model_copy(deep=True) for m in messages)
        tools = tuple(t.model_copy(deep=True) for t in tools)
        validate_context(messages, tools)
        example = PreferenceExample(
            dataset_id=dataset_id,
            agent_id=agent_id,
            agent_name=agent_name,
            agent_version=agent_version,
            messages=messages,
            tools=tools,
            response_schema=response_schema,
            context_fingerprint=context_fingerprint(messages, tools, response_schema),
            policy=policy,
            **(source_data or {"source": "custom"}),
        )
        clean_data, changed = policy.clean(example.model_dump(mode="json"))
        if changed:
            raise ValueError(
                "Context would require redaction; remove sensitive content before creating an exact comparison"
            )
        example = PreferenceExample.model_validate(clean_data)
        await self.repository.save(example)
        return example

    async def create_comparison(
        self,
        example_id: str,
        config_a: ModelConfig,
        config_b: ModelConfig,
        *,
        original_a: bool = False,
    ) -> PreferenceComparison:
        example = await self.required("preference_examples", example_id)
        if example.response_schema is None and config_a.tool_calling != config_b.tool_calling:
            raise ValueError("Preference candidates must use the same input protocol")
        if example.source == "recorded":
            await self.source(example.source_invocation_id)
        candidates = [
            CandidateResponse(
                example_id=example_id,
                requested_model=ModelConfig.model_validate(c.model_dump(mode="json")),
                context_fingerprint=example.context_fingerprint,
            )
            for c in (config_a, config_b)
        ]
        for candidate, private in zip(candidates, (config_a, config_b), strict=True):
            if private.api_key is not None:
                self._credentials[candidate.id] = private.model_copy(deep=True)
            self.protect_secret(private.api_key)
        if original_a:
            if example.source != "recorded":
                raise ValueError("An original candidate requires a recorded invocation")
            _, run, invocation = await self.source(example.source_invocation_id)
            if invocation.response is None:
                raise ValueError("The original recorded response was not retained")
            self._credentials.pop(candidates[0].id, None)
            candidates[0] = CandidateResponse(
                example_id=example_id,
                source="recorded",
                source_invocation_id=invocation.id,
                requested_model=ModelConfig.model_validate(run.model_config_snapshot),
                context_fingerprint=example.context_fingerprint,
                status="completed",
                response=invocation.response,
                duration_seconds=invocation.duration_seconds,
                finished_at=invocation.finished_at,
            )
        dataset = await self.required("preference_datasets", example.dataset_id)
        policy = self._policy(dataset).model_copy(
            update={
                "sensitive_fields": example.policy.sensitive_fields,
                "patterns": example.policy.patterns,
            }
        )
        cleaned = []
        for candidate in candidates:
            data, changed = policy.clean(candidate.model_dump(mode="json"))
            clean = CandidateResponse.model_validate(data)
            clean.content_redacted = changed
            cleaned.append(clean)
        candidates = cleaned
        comparison = self._comparison(example, candidates)
        await self.repository.save(*candidates, comparison)
        return comparison

    def _comparison(
        self, example: PreferenceExample, candidates: list[CandidateResponse]
    ) -> PreferenceComparison:
        order = [c.id for c in candidates]
        secrets.SystemRandom().shuffle(order)
        return PreferenceComparison(
            dataset_id=example.dataset_id,
            example_id=example.id,
            candidate_ids=tuple(c.id for c in candidates),
            display_order=tuple(order),
        )

    async def regenerate(self, comparison_id: str, candidate_id: str) -> PreferenceComparison:
        comparison = await self.required("preference_comparisons", comparison_id)
        if comparison.status in ("pending", "generating"):
            raise SessionBusy("Finish or cancel generation before creating a revision")
        if candidate_id not in comparison.candidate_ids:
            raise ValueError("Candidate does not belong to this comparison")
        example = await self.required("preference_examples", comparison.example_id)
        candidates = []
        for identifier in comparison.candidate_ids:
            candidate = await self.required("preference_candidates", identifier)
            if identifier == candidate_id:
                previous_key = candidate.id
                candidate = CandidateResponse(
                    example_id=example.id,
                    requested_model=candidate.requested_model,
                    context_fingerprint=example.context_fingerprint,
                )
                if previous_key in self._credentials:
                    self._credentials[candidate.id] = self._credentials[previous_key]
            candidates.append(candidate)
        revised = self._comparison(example, candidates)
        await self.repository.save(*candidates, revised)
        return revised

    def start_generation(
        self, comparison_id: str, factory: BackendFactory, *, allow_remote: bool = False
    ) -> asyncio.Task:
        if self.tasks or self.running:
            raise SessionBusy("Generation is already active")
        self.generation_errors.pop(comparison_id, None)
        task = asyncio.create_task(self.generate(comparison_id, factory, allow_remote=allow_remote))
        self.tasks[comparison_id] = task

        def finished(job: asyncio.Task) -> None:
            self.tasks.pop(comparison_id, None)
            if not job.cancelled() and job.exception():
                logging.getLogger(__name__).error("preference_generation_storage_failure")

        task.add_done_callback(finished)
        return task

    async def generate(
        self, comparison_id: str, factory: BackendFactory, *, allow_remote: bool = False
    ) -> PreferenceComparison:
        await self.start()
        if self.running:
            raise SessionBusy("Generation is already active")
        comparison = await self.required("preference_comparisons", comparison_id)
        if comparison.status != "pending":
            raise ValueError("Create a new comparison to regenerate historical candidates")
        for candidate_id in comparison.candidate_ids:
            pending = await self.required("preference_candidates", candidate_id)
            if (
                pending.status == "pending"
                and requires_remote_acknowledgement(pending.requested_model)
                and not allow_remote
            ):
                raise RemoteInferenceConsentRequired(
                    "Non-local inference requires explicit allow_remote=True"
                )
        self.running[comparison_id] = asyncio.current_task()
        try:
            example = await self.required("preference_examples", comparison.example_id)
            if example.source == "recorded":
                await self.source(example.source_invocation_id)
            dataset = await self.required("preference_datasets", example.dataset_id)
            policy = self._policy(dataset).model_copy(
                update={
                    "sensitive_fields": example.policy.sensitive_fields,
                    "patterns": example.policy.patterns,
                }
            )
            comparison.status = "generating"
            await self.repository.save(comparison)
            for identifier in comparison.candidate_ids:
                candidate = await self.required("preference_candidates", identifier)
                if candidate.status == "completed":
                    continue
                if candidate.status != "pending":
                    raise ValueError("Create a revision for a failed/cancelled candidate")
                candidate.status = "generating"
                await self.repository.save(candidate)
                try:
                    private = self._credentials.get(candidate.id, candidate.requested_model)
                    if self.resolve_model:
                        private = self.resolve_model(example.agent_id, private)
                    if private.model_dump(mode="json") != candidate.requested_model.model_dump(
                        mode="json"
                    ):
                        raise ValueError(
                            "Credential resolution cannot change public model settings"
                        )
                    self.protect_secret(private.api_key)
                    policy = self._policy(dataset).model_copy(
                        update={
                            "sensitive_fields": example.policy.sensitive_fields,
                            "patterns": example.policy.patterns,
                        }
                    )
                    request = candidate.model_copy(update={"requested_model": private})
                    async with factory(example.agent_id, private) as backend:
                        completed = await self.generator.generate(example, request, backend)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - never expose factory/SDK exceptions
                    completed = candidate.model_copy(
                        update={
                            "status": "failed",
                            "error": type(exc).__name__,
                            "finished_at": now(),
                        }
                    )
                data, changed = policy.clean(completed.model_dump(mode="json"))
                completed = CandidateResponse.model_validate(data)
                completed.content_redacted = changed
                await self.repository.save(completed)
            candidates = [
                await self.required("preference_candidates", i) for i in comparison.candidate_ids
            ]
            comparison.status = (
                "completed" if all(c.status == "completed" for c in candidates) else "failed"
            )
            await self.repository.save(comparison)
            return comparison
        except asyncio.CancelledError:
            try:
                await asyncio.shield(self._cancel_pending(comparison_id))
            except StorageError:
                logging.getLogger(__name__).error("preference_cancellation_storage_failure")
            raise
        except Exception as exc:
            self.generation_errors[comparison_id] = type(exc).__name__
            try:
                await asyncio.shield(
                    self._cancel_pending(comparison_id, error="generation_failed", status="failed")
                )
            except StorageError:
                logging.getLogger(__name__).error("preference_terminal_storage_failure")
            raise
        finally:
            self.running.pop(comparison_id, None)

    async def _cancel_pending(
        self, comparison_id: str, *, error: str = "generation_cancelled", status: str = "cancelled"
    ) -> None:
        comparison = await self.repository.get("preference_comparisons", comparison_id)
        if comparison is None or comparison.status not in ("pending", "generating"):
            return
        records = []
        for identifier in comparison.candidate_ids:
            candidate = await self.repository.get("preference_candidates", identifier)
            if candidate and candidate.status in ("pending", "generating"):
                candidate.status = status
                candidate.error = error
                candidate.finished_at = now()
                records.append(candidate)
        comparison.status = status
        await self.repository.save(*records, comparison)

    async def cancel(self, comparison_id: str) -> None:
        task = self.tasks.get(comparison_id) or self.running.get(comparison_id)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await self._cancel_pending(comparison_id)

    async def label(
        self,
        comparison_id: str,
        *,
        outcome: Outcome,
        chosen_candidate_id: str | None = None,
        reason: str | None = None,
        tags: Sequence[QualityTag] = (),
        expected_revision: int = 0,
        label_source: str = "human",
    ) -> PreferenceLabel:
        if label_source != "human":
            raise ValueError(
                "Automated judging is not implemented; labels must be explicit human annotations"
            )
        comparison = await self.required("preference_comparisons", comparison_id)
        if comparison.status in ("pending", "generating"):
            raise SessionBusy("Finish candidate generation before labeling")
        candidates = [
            await self.required("preference_candidates", i) for i in comparison.candidate_ids
        ]
        rejected = None
        if outcome in ("preferred", "tie", "neither") and comparison.status != "completed":
            raise ValueError("Incomplete comparisons can only be skipped")
        if outcome in ("preferred", "tie", "neither") and not all(
            c.status == "completed" and c.response is not None for c in candidates
        ):
            raise ValueError("Incomplete comparisons can only be skipped")
        if outcome == "preferred":
            if chosen_candidate_id not in comparison.candidate_ids:
                raise ValueError("Choose an actual candidate ID from this comparison")
            rejected = next(i for i in comparison.candidate_ids if i != chosen_candidate_id)
        elif chosen_candidate_id is not None:
            raise ValueError("Tie, neither and skip decisions have no chosen candidate")
        dataset = await self.required("preference_datasets", comparison.dataset_id)
        label = PreferenceLabel(
            comparison_id=comparison_id,
            outcome=outcome,
            chosen_candidate_id=chosen_candidate_id,
            rejected_candidate_id=rejected,
            reason=reason,
            tags=tuple(dict.fromkeys(tags)),
            synthetic=dataset.synthetic,
        )
        data, _ = self._policy(dataset).clean(label.model_dump(mode="json"))
        saved = await self.repository.save_label(
            PreferenceLabel.model_validate(data), expected_revision
        )
        return saved

    async def summary(self, dataset_id: str) -> dict:
        dataset = await self.required("preference_datasets", dataset_id)
        comparisons = await collect(self.repository, "preference_comparisons", dataset_id)
        counts = {
            "examples": len(await collect(self.repository, "preference_examples", dataset_id)),
            "comparisons": len(comparisons),
            "preferred": 0,
            "tie": 0,
            "neither": 0,
            "skip": 0,
            "unlabeled": 0,
        }
        for comparison in comparisons:
            labels = await self.repository.list(
                "preference_labels", parent_id=comparison.id, limit=1
            )
            counts[labels[0].outcome if labels else "unlabeled"] += 1
        return {"dataset": dataset, "counts": counts}

    async def delete_dataset(self, dataset_id: str) -> None:
        for comparison in await collect(self.repository, "preference_comparisons", dataset_id):
            await self.cancel(comparison.id)
        await self.repository.delete("preference_datasets", dataset_id)

    async def delete_comparison(self, comparison_id: str) -> None:
        await self.cancel(comparison_id)
        await self.repository.delete("preference_comparisons", comparison_id)
