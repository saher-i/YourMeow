"""Reproducible local recording baseline. Uses only a deterministic offline backend."""

import argparse
import asyncio
import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from yourmeow import AgentConfig, AgentResponse, MockBackend, ModelConfig, ToolCallRequest, YourMeow
from yourmeow.runtime.graph import LangGraphRuntime
from yourmeow.sessions import RecordingPolicy, SessionService
from yourmeow.sessions.sqlite import SQLiteRepository
from yourmeow.tools import tool


@tool
def double(value: float) -> dict:
    """Double a supplied number."""
    return {"value": value * 2}


class Backend(MockBackend):
    async def run(self, *, config, messages, tools):
        if messages[-1].role == "tool":
            return AgentResponse(content="The recorded tool returned 4.")
        return AgentResponse(
            content="",
            tool_calls=(ToolCallRequest(id="call", name="double", arguments={"value": 2}),),
        )


class Agent(YourMeow):
    def get_tools(self):
        return [double]


async def benchmark(samples: int, streaming: bool = False) -> dict:
    output = {}
    with tempfile.TemporaryDirectory(prefix="yourmeow-benchmark-") as temp:
        for mode in ("off", "metadata", "full"):
            path = Path(temp) / f"{mode}.sqlite3"
            repo = SQLiteRepository(path) if mode != "off" else None
            service = SessionService(repo)
            await service.start()
            durations = []
            event_count = 0
            for index in range(samples + 3):
                handle = await service.create(
                    "benchmark", "Benchmark", policy=RecordingPolicy(mode=mode)
                )
                async with Agent(
                    config=AgentConfig(
                        name="Benchmark", model=ModelConfig(provider="mock", name="deterministic")
                    ),
                    backend=Backend(),
                    runtime=LangGraphRuntime(),
                    owns_backend=True,
                ) as agent:
                    started = perf_counter()
                    execution = service.execution(handle, agent, "Double two.")
                    if streaming:
                        async for _ in execution.stream():
                            pass
                        result = execution.result
                    else:
                        result = await execution.run()
                    elapsed = (perf_counter() - started) * 1000
                    assert result.status == "completed"
                    if index >= 3:
                        durations.append(elapsed)
                    if repo and index == samples + 2:
                        event_count = len(
                            await repo.list("runtime_events", parent_id=result.run_id)
                        )
            size = (
                sum(
                    p.stat().st_size
                    for p in Path(temp).glob(f"{mode}.sqlite3*")
                    if not str(p).endswith(".lock")
                )
                if repo
                else 0
            )
            await service.aclose()
            median = statistics.median(durations)
            output[mode] = {
                "samples": samples,
                "warmup": 3,
                "median_ms": round(median, 3),
                "p95_ms": round(sorted(durations)[int(0.95 * (samples - 1))], 3),
                "events_per_run": event_count if repo else None,
                "database_and_wal_bytes": size,
                "overhead_median_ms": round(median - output["off"]["median_ms"], 3)
                if mode != "off"
                else 0,
            }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    if args.samples < 5:
        parser.error("Use at least five samples")
    print(json.dumps(asyncio.run(benchmark(args.samples, args.stream)), indent=2))
