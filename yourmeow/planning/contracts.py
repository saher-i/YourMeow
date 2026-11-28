"""Provider-neutral router boundary; no provider imports."""

from collections.abc import Sequence
from typing import Protocol

from ..core.models import Message
from .models import RouterConfig, RoutingTrace


class Router(Protocol):
    async def route(self, config: RouterConfig, messages: Sequence[Message]) -> RoutingTrace: ...
    async def aclose(self) -> None: ...
