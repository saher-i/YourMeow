import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

from yourmeow import AgentConfig, Message, MockBackend, ModelConfig
from yourmeow.inference import ProfilingBackend


async def main(output: Path):
    backend = MockBackend()
    config = AgentConfig(name="Notebook", model=ModelConfig(provider="mock", name="offline"))
    args = {
        "config": config,
        "messages": [Message(role="user", content="synthetic benchmark")],
        "tools": [],
    }
    results = {}
    for label, b, n in [
        ("direct", backend, 1000),
        ("profile", ProfilingBackend(backend), 1000),
        ("profile-memory", ProfilingBackend(backend, memory=True), 100),
    ]:
        samples = []
        for i in range(n + 10):
            start = time.perf_counter_ns()
            await b.run(**args)
            elapsed = (time.perf_counter_ns() - start) / 1000
            if i >= 10:
                samples.append(elapsed)
        results[label] = {
            "samples": n,
            "median_microseconds": statistics.median(samples),
            "p95_microseconds": sorted(samples)[int(0.95 * n) - 1],
        }
    with output.open("x") as file:
        file.write(json.dumps(results, indent=2))
    print(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Synthetic boundary overhead; new output only")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(main(parser.parse_args().output))
