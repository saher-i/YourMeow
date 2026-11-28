"""Optional profiling API. No provider SDK or memory dependency is imported eagerly."""

from .models import InferenceMetrics, Measurement

__all__ = [
    "InferenceMetrics",
    "Measurement",
    "ProfilingBackend",
    "ReplayCase",
    "ReplayResult",
    "aggregate",
    "profile",
    "replay_pairs",
    "run_benchmark",
]


def __getattr__(name: str):
    if name in ("ProfilingBackend", "profile"):
        from . import profiler

        return getattr(profiler, name)
    if name in ("ReplayCase", "ReplayResult", "replay_pairs"):
        from importlib import import_module

        return getattr(import_module(".replay", __name__), name)
    if name in ("run_benchmark", "aggregate"):
        from importlib import import_module

        module = import_module(".benchmark", __name__)
        return getattr(module, name)
    raise AttributeError(name)
