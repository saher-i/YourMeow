"""Validate untrusted arguments and execute sequentially without retries."""

import asyncio
import inspect
import json
from copy import deepcopy
from time import monotonic

from jsonschema import Draft202012Validator
from pydantic import BaseModel, JsonValue

from ..core.models import ToolCallRequest
from .registry import ExecutableTool, ToolRegistry


class ToolResult(BaseModel):
    tool_call_id: str
    tool_name: str
    success: bool
    output: JsonValue = None
    error: str | None = None
    duration_seconds: float = 0


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, default_timeout: float = 10) -> None:
        self.registry = registry
        self.default_timeout = default_timeout

    def validate(self, call: ToolCallRequest) -> tuple[ExecutableTool | None, str | None]:
        entry = self.registry.lookup(call.name)
        if entry is None:
            return None, "unknown_tool"
        try:
            json.dumps(call.arguments, allow_nan=False)
        except (TypeError, ValueError):
            return None, "invalid_arguments"
        if not Draft202012Validator(entry.definition.input_schema).is_valid(call.arguments):
            return None, "invalid_arguments"
        try:
            inspect.signature(entry.function).bind(**call.arguments)
        except TypeError:
            return None, "invalid_arguments"
        return entry, None

    async def execute(self, call: ToolCallRequest) -> ToolResult:
        started = monotonic()
        entry, error = self.validate(call)
        output = None
        if entry is not None:
            arguments = deepcopy(call.arguments)
            validating_output = False
            try:
                async with asyncio.timeout(entry.timeout or self.default_timeout):
                    if inspect.iscoroutinefunction(entry.function):
                        output = await entry.function(**arguments)
                    else:
                        output = await asyncio.to_thread(entry.function, **arguments)

                    validating_output = True

                    # Deliberately reject implicit serializers and non-JSON Python containers.
                    def check(value: object) -> None:
                        if value is None or type(value) in (str, bool, int, float):
                            return
                        if type(value) is list:
                            for item in value:
                                check(item)
                            return
                        if type(value) is dict and all(type(k) is str for k in value):
                            for item in value.values():
                                check(item)
                            return
                        raise TypeError("Unsupported output")

                    check(output)
                    json.dumps(output, allow_nan=False)
            except TimeoutError:
                error = "tool_timeout"
            except (TypeError, ValueError):
                error = "invalid_output" if validating_output else "tool_failure"
            except Exception:  # noqa: BLE001 - never send implementation details to the model
                error = "tool_failure"
        return ToolResult(
            tool_call_id=call.id,
            tool_name=call.name,
            success=error is None,
            output=output if error is None else None,
            error=error,
            duration_seconds=monotonic() - started,
        )
