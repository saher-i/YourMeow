"""Redaction is applied before repository calls, never after writing raw data."""

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .models import Mode


class RecordingPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    mode: Mode = "off"
    sensitive_fields: tuple[str, ...] = (
        "api_key",
        "authorization",
        "password",
        "secret",
        "access_token",
        "refresh_token",
    )
    patterns: tuple[str, ...] = ()
    secrets: tuple[SecretStr, ...] = Field(default=(), exclude=True, repr=False)

    @field_validator("patterns")
    @classmethod
    def valid_patterns(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        try:
            for pattern in value:
                re.compile(pattern)
        except re.error:
            raise ValueError("Invalid recording redaction pattern") from None
        return value

    def clean(self, value: Any) -> tuple[Any, bool]:
        """Return a JSON-native copy and whether content changed. Free text is best effort."""
        changed = False
        literals = [s.get_secret_value() for s in self.secrets if s.get_secret_value()]
        patterns = [
            r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]+",
            r"\bsk-[A-Za-z0-9_-]{8,}",
            r"(?i)\b(?:api[_ -]?key|password|authorization|access[_ -]?token)\s*[:=]\s*[^\s,;]+",
            *self.patterns,
        ]
        for pattern in patterns:
            re.compile(pattern)  # Fail before persistence on invalid policy.

        def visit(item: Any) -> Any:
            nonlocal changed
            if isinstance(item, dict):
                return {
                    k: "[REDACTED]"
                    if k.lower() in {name.lower() for name in self.sensitive_fields}
                    and not isinstance(v, dict)
                    and v is not None
                    else visit(v)
                    for k, v in item.items()
                }
            if isinstance(item, (list, tuple)):
                return [visit(v) for v in item]
            if isinstance(item, str):
                result = item
                # Tool messages contain JSON text. Redact their structured sensitive fields too.
                if item.lstrip().startswith(("{", "[")):
                    try:
                        parsed = json.loads(item)
                    except ValueError:
                        pass
                    else:
                        cleaned = visit(parsed)
                        if cleaned != parsed:
                            result = canonical(cleaned)
                            changed = True
                for literal in literals:
                    result = result.replace(literal, "[REDACTED]")
                for pattern in patterns:
                    result = re.sub(pattern, "[REDACTED]", result)
                if result != item:
                    changed = True
                return result
            return item

        result = visit(value)
        # Key-based redaction also counts as lost content.
        changed |= canonical(result) != canonical(value)
        return result, changed


def canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def fingerprint(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()
