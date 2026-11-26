"""Local development Studio; install yourmeow[studio] before importing."""

try:
    from .server import Studio
except ModuleNotFoundError as exc:
    if exc.name != "fastapi":
        raise
    raise ImportError('Install Studio support: pip install "yourmeow[studio]"') from None

__all__ = ["Studio"]
