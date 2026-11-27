"""Optional profiling API. No provider SDK or memory dependency is imported eagerly."""

from .models import InferenceMetrics, Measurement

__all__ = [
    "InferenceMetrics",
    "Measurement",
    "ProfilingBackend",
    "aggregate",
    "profile",
    "run_benchmark",
]


def __getattr__(name: str):
    if name in ("ProfilingBackend", "profile"):
        from . import profiler

        return getattr(profiler, name)
    if name in ("run_benchmark", "aggregate"):
        from importlib import import_module

        module = import_module(".benchmark", __name__)
        return getattr(module, name)
    raise AttributeError(name)
