"""Opt-in bounded periodic memory samples. RSS is not GPU allocation accounting."""

import asyncio
import os

from .models import InferenceMetrics, Measurement


class MemorySampler:
    def __init__(self, process_ids: tuple[int, ...] = (), interval: float = 0.1) -> None:
        if interval < 0.02 or any(type(pid) is not int or pid <= 0 for pid in process_ids):
            raise ValueError(
                "Use positive PIDs and a memory sampling interval of at least 0.02 seconds"
            )
        try:
            import psutil
        except ImportError:
            raise ImportError(
                'Install memory sampling: pip install "yourmeow[inference]"'
            ) from None
        self.psutil, self.ids, self.interval = psutil, tuple(set(process_ids)), interval
        self.values: dict[str, float] = {}
        self.task: asyncio.Task | None = None

    def sample(self) -> None:
        p = self.psutil
        try:
            rss = p.Process(os.getpid()).memory_info().rss
            self.values.setdefault("client_rss_bytes", rss)
            self.values["sampled_peak_client_rss_bytes"] = max(
                self.values.get("sampled_peak_client_rss_bytes", 0), rss
            )
            available = p.virtual_memory().available
            self.values.setdefault("system_available_bytes", available)
            self.values["minimum_system_available_bytes"] = min(
                self.values.get("minimum_system_available_bytes", available), available
            )
            self.values["system_swap_used_bytes"] = p.swap_memory().used
            if self.ids:
                observed = sum(p.Process(pid).memory_info().rss for pid in self.ids)
                self.values.setdefault("observed_processes_rss_bytes", observed)
                self.values["sampled_peak_observed_processes_rss_bytes"] = max(
                    self.values.get("sampled_peak_observed_processes_rss_bytes", 0), observed
                )
        except (p.Error, OSError):
            # Missing/inaccessible process data remains unavailable, not zero.
            return

    async def start(self) -> None:
        self.sample()

        async def loop():
            while True:
                await asyncio.sleep(self.interval)
                self.sample()

        self.task = asyncio.create_task(loop())

    async def close(self) -> InferenceMetrics:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.sample()
        return InferenceMetrics(
            values={
                k: Measurement(value=v, unit="bytes", source="client_measured")
                for k, v in self.values.items()
            }
        )
