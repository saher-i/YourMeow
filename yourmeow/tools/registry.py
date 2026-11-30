"""Per-execution exact-name registry and explicit callable/schema association."""

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, get_type_hints

from jsonschema import Draft202012Validator
from pydantic import ConfigDict, create_model

from ..core.models import ToolDefinition, ToolResult


@dataclass(frozen=True)
class ExecutableTool:
    definition: ToolDefinition
    function: Callable[..., Any]
    timeout: float | None = None
    # Trusted application callback; never a model-provided return-direct flag.
    final_response: Callable[[ToolResult], str | None] | None = None

    def __post_init__(self) -> None:
        Draft202012Validator.check_schema(self.definition.input_schema)
        if self.definition.input_schema.get("type") != "object":
            raise ValueError("Tool schema must describe an object")
        if self.timeout is not None and self.timeout <= 0:
            raise ValueError("Tool timeout must be positive")
        if not callable(self.function):
            raise TypeError("Tool implementation must be callable")


def tool(function: Callable[..., Any]) -> ExecutableTool:
    """Generate an object schema from annotated named parameters; no coercion at execution."""
    hints = get_type_hints(function, include_extras=True)
    fields: dict[str, Any] = {}
    for name, param in inspect.signature(function).parameters.items():
        if param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
            raise ValueError("Tools require named parameters, without *args or **kwargs")
        if name not in hints:
            raise ValueError("Tool parameters require type annotations")
        fields[name] = (hints[name], ... if param.default is param.empty else param.default)
    model = create_model(
        function.__name__ + "Arguments", __config__=ConfigDict(extra="forbid"), **fields
    )
    return ExecutableTool(
        ToolDefinition(
            name=function.__name__,
            description=inspect.getdoc(function) or function.__name__,
            input_schema=model.model_json_schema(),
        ),
        function,
    )


class ToolRegistry:
    def __init__(self, tools: Sequence[ExecutableTool | ToolDefinition] = ()) -> None:
        self._tools: dict[str, ExecutableTool | ToolDefinition] = {}
        for entry in tools:
            self.register(entry)

    def register(self, entry: ExecutableTool | ToolDefinition) -> None:
        name = entry.definition.name if isinstance(entry, ExecutableTool) else entry.name
        if name in self._tools:
            raise ValueError(f"Duplicate tool name: {name}")
        self._tools[name] = entry

    def lookup(self, name: str) -> ExecutableTool | None:
        entry = self._tools.get(name)
        return entry if isinstance(entry, ExecutableTool) else None

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(
            e.definition if isinstance(e, ExecutableTool) else e for e in self._tools.values()
        )
