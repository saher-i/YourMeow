"""Strict preference exports with explicit exclusion statistics; no training dependency."""

from collections import Counter
from typing import Literal

from ..core.models import AgentResponse
from ..sessions.policy import canonical
from .generator import context_fingerprint
from .service import PreferenceService, collect


def output_identity(response: AgentResponse) -> dict:
    # Provider-generated call IDs are correlation metadata, not a meaningful preference.
    return {
        "content": response.content,
        "tool_calls": [{"name": c.name, "arguments": c.arguments} for c in response.tool_calls],
    }


def assistant(response: AgentResponse) -> dict:
    return {
        "role": "assistant",
        "content": response.content,
        "tool_calls": [c.model_dump(mode="json") for c in response.tool_calls],
    }


async def export_dataset(
    service: PreferenceService,
    dataset_id: str,
    *,
    format: Literal["native", "dpo"] = "native",
    include_synthetic: bool = False,
) -> dict:
    if format not in ("native", "dpo"):
        raise ValueError("Unknown export format")
    dataset = await service.required("preference_datasets", dataset_id)
    comparisons = await collect(service.repository, "preference_comparisons", dataset_id)
    records = []
    excluded = Counter()
    seen = set()
    for comparison in comparisons:
        example = await service.repository.get("preference_examples", comparison.example_id)
        labels = await service.repository.list(
            "preference_labels", parent_id=comparison.id, limit=1
        )
        label = labels[0] if labels else None
        reason = None
        if not example:
            reason = "missing_context"
        elif dataset.policy.mode != "full" or example.policy.mode != "full":
            reason = "recording_policy"
        elif (
            context_fingerprint(example.messages, example.tools, example.response_schema)
            != example.context_fingerprint
        ):
            reason = "context_fingerprint_mismatch"
        elif label is None:
            reason = "unlabeled"
        elif (dataset.synthetic or label.synthetic) and not include_synthetic:
            reason = "synthetic_verification"
        elif label.outcome != "preferred":
            reason = label.outcome
        elif comparison.status != "completed":
            reason = "incomplete_comparison"
        candidates = {}
        if reason is None:
            for identifier in comparison.candidate_ids:
                candidate = await service.repository.get("preference_candidates", identifier)
                candidates[identifier] = candidate
            if {label.chosen_candidate_id, label.rejected_candidate_id} != set(
                comparison.candidate_ids
            ):
                reason = "invalid_orientation"
            elif any(
                c is None or c.status != "completed" or c.response is None
                for c in candidates.values()
            ):
                reason = "incomplete_candidate"
            elif any(c.content_redacted for c in candidates.values()):
                reason = "redacted_candidate"
            elif any(
                c.context_fingerprint != example.context_fingerprint for c in candidates.values()
            ):
                reason = "context_fingerprint_mismatch"
        if reason is None:
            chosen = candidates[label.chosen_candidate_id]
            rejected = candidates[label.rejected_candidate_id]
            left, right = assistant(chosen.response), assistant(rejected.response)
            chosen_identity, rejected_identity = (
                output_identity(chosen.response),
                output_identity(rejected.response),
            )
            if canonical(chosen_identity) == canonical(rejected_identity):
                reason = "identical_outputs"
            elif any(
                not c.response.content.strip() and not c.response.tool_calls
                for c in (chosen, rejected)
            ):
                reason = "empty_output"
            elif format == "dpo" and example.response_schema is not None:
                reason = "structured_protocol_not_supported"
            elif format == "dpo" and (
                example.tools
                or any(m.role == "tool" or m.tool_calls for m in example.messages)
                or chosen.response.tool_calls
                or rejected.response.tool_calls
            ):
                reason = "tool_context_not_supported"
            elif format == "dpo" and any(
                m.role not in ("system", "user", "assistant") for m in example.messages
            ):
                reason = "unsupported_role"
            key = canonical(
                [
                    example.context_fingerprint,
                    *sorted((canonical(chosen_identity), canonical(rejected_identity))),
                ]
            )
            if reason is None and key in seen:
                reason = "duplicate_pair"
        if reason:
            excluded[reason] += 1
            continue
        seen.add(key)
        prompt = [m.model_dump(mode="json") for m in example.messages]
        if format == "dpo":
            records.append(
                {
                    "prompt": [{"role": m.role, "content": m.content} for m in example.messages],
                    "chosen": [{"role": "assistant", "content": chosen.response.content}],
                    "rejected": [{"role": "assistant", "content": rejected.response.content}],
                }
            )
        else:
            records.append(
                {
                    "schema_version": "1.0",
                    "dataset_id": dataset.id,
                    "agent_id": example.agent_id,
                    "agent_name": example.agent_name,
                    "agent_version": example.agent_version,
                    "example_id": example.id,
                    "comparison_id": comparison.id,
                    "label_source": label.label_source,
                    "synthetic": label.synthetic,
                    "prompt": prompt,
                    "tools": [t.model_dump(mode="json") for t in example.tools],
                    **(
                        {"response_schema": example.response_schema}
                        if example.response_schema is not None
                        else {}
                    ),
                    "chosen": left,
                    "rejected": right,
                    "chosen_candidate_id": chosen.id,
                    "rejected_candidate_id": rejected.id,
                    "reason": label.reason,
                    "tags": label.tags,
                    "label": label.model_dump(mode="json"),
                    "context_fingerprint": example.context_fingerprint,
                    "recording_policy": example.policy.model_dump(mode="json"),
                    "source": {
                        k: v
                        for k, v in example.model_dump(mode="json").items()
                        if k.startswith("source")
                    },
                    "candidate_provenance": {
                        c.id: c.model_dump(mode="json") for c in candidates.values()
                    },
                    "display_order": comparison.display_order,
                    "blind": comparison.blind,
                    "equivalence": comparison.equivalence,
                }
            )
    return {
        "schema_version": "1.0",
        "format": format,
        "jsonl": "".join(canonical(r) + "\n" for r in records),
        "statistics": {
            "total_examples": len(
                await collect(service.repository, "preference_examples", dataset_id)
            ),
            "total_comparisons": len(comparisons),
            "exported_strict_preferences": len(records),
            "excluded_examples": sum(excluded.values()),
            "excluded_comparisons": sum(excluded.values()),
            "exclusion_reasons": dict(sorted(excluded.items())),
        },
        "synthetic_included": include_synthetic,
    }
