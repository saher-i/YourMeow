"""Finite benchmark workloads, not an agent scheduler or response cache."""

import asyncio
import math
from collections.abc import Awaitable, Callable, Sequence
from time import monotonic

from pydantic import BaseModel, ConfigDict

from ..core.config import AgentConfig
from ..core.interfaces import ExecutionBackend
from ..core.models import Message, ToolDefinition
from .profiler import ProfileSample, profile


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str
    config: AgentConfig
    messages: tuple[Message, ...]
    tools: tuple[ToolDefinition, ...] = ()
    streaming: bool = False


def aggregate(samples: Sequence[ProfileSample]) -> dict:
    names = sorted({k for sample in samples for k in sample.metrics.values})
    result = {}
    for name in names:
        measures = [
            s.metrics.values[name]
            for s in samples
            if s.status == "completed" and name in s.metrics.values
        ]
        # Do not mix differently sourced measurements into one opaque percentile.
        for source in sorted({m.source for m in measures}):
            group = [m for m in measures if m.source == source]
            values = sorted(m.value for m in group)

            def percentile(p, values=values):
                return values[max(0, math.ceil(p * len(values)) - 1)]

            result[f"{name}:{source}"] = {
                "count": len(values),
                "unit": group[0].unit,
                "source": source,
                "p50": percentile(0.5),
                "p95": percentile(0.95),
                "p99": percentile(0.99),
            }
    return {
        "schema_version": "1.0",
        "samples": len(samples),
        "completed": sum(s.status == "completed" for s in samples),
        "failed": sum(s.status == "failed" for s in samples),
        "percentile_method": "nearest_rank",
        "metrics": result,
    }


async def run_benchmark(
    backend: ExecutionBackend,
    cases: Sequence[BenchmarkCase],
    *,
    warmups: int = 1,
    repeats: int = 3,
    concurrency: int = 1,
    memory: bool = False,
    process_ids: tuple[int, ...] = (),
    include_response: bool = False,
    on_sample: Callable[[ProfileSample, bool], Awaitable[None]] | None = None,
) -> dict:
    if warmups < 0 or repeats < 1 or not 1 <= concurrency <= 4 or not cases:
        raise ValueError("Use nonempty cases, warmups>=0, repeats>=1 and concurrency 1..4")

    async def invoke(case):
        return await profile(
            backend,
            config=case.config,
            messages=case.messages,
            tools=case.tools,
            streaming=case.streaming,
            label=case.name,
            memory=memory,
            process_ids=process_ids,
            include_response=include_response,
        )

    warm = []
    for case in cases:
        for _ in range(warmups):
            sample = await invoke(case)
            warm.append(sample)
            if on_sample:
                await on_sample(sample, True)
    semaphore = asyncio.Semaphore(concurrency)

    async def bounded(case):
        async with semaphore:
            sample = await invoke(case)
            if on_sample:
                await on_sample(sample, False)
            return sample

    started = monotonic()
    samples = await asyncio.gather(*(bounded(case) for case in cases for _ in range(repeats)))
    elapsed = monotonic() - started
    groups = {
        name: aggregate([s for s in samples if s.label == name])
        for name in dict.fromkeys(s.label for s in samples)
    }
    known_output = [s.metrics.values.get("output_tokens") for s in samples]
    return {
        "schema_version": "1.0",
        "warmups": [s.model_dump(mode="json") for s in warm],
        "samples": [s.model_dump(mode="json") for s in samples],
        "groups": groups,
        "concurrency": concurrency,
        "batch_wall_seconds": elapsed,
        "completed_requests_per_second": sum(s.status == "completed" for s in samples) / elapsed,
        "aggregate_output_tokens_per_second": sum(m.value for m in known_output) / elapsed
        if all(m is not None for m in known_output)
        else None,
    }
