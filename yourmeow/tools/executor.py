"""Validate untrusted arguments and execute sequentially without retries."""

import asyncio
import inspect
import json
from copy import deepcopy
from time import monotonic

from jsonschema import Draft202012Validator

from ..core.models import ToolCallRequest, ToolResult
from .registry import ExecutableTool, ToolRegistry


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

    def validation_details(self, call: ToolCallRequest) -> dict:
        """Describe schema locations/rules without echoing untrusted argument values."""
        entry = self.registry.lookup(call.name)
        issues = []
        if entry is not None:
            for error in Draft202012Validator(entry.definition.input_schema).iter_errors(
                call.arguments
            ):
                issues.append(
                    {
                        "path": list(error.absolute_path),
                        "schema_path": list(error.absolute_schema_path),
                        "rule": error.validator,
                    }
                )
                if len(issues) >= 20:
                    break
        return {
            "issues": issues,
            "message": "Arguments failed validation. This tool cannot be retried during this user request; respond or ask for clarification.",
        }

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
            retryable=False if error == "invalid_arguments" else None,
            error_details=self.validation_details(call) if error == "invalid_arguments" else None,
            duration_seconds=monotonic() - started,
        )
