"""Sanitized provider-independent failures. Raw provider exceptions are not chained."""


class LLMError(Exception):
    """Base connector failure."""


class ConfigurationError(LLMError):
    pass


class AuthenticationError(LLMError):
    pass


class ProviderUnavailableError(LLMError):
    pass


class RequestTimeoutError(LLMError):
    pass


class RateLimitError(LLMError):
    pass


class CapabilityError(LLMError):
    pass


class InvalidResponseError(LLMError):
    pass


class MalformedToolArgumentsError(InvalidResponseError):
    pass


def translate(exc: Exception) -> LLMError:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    if status in (401, 403) or name == "AuthenticationError":
        return AuthenticationError(
            "Provider rejected credentials; check the selected provider API key."
        )
    if status == 429 or name == "RateLimitError":
        return RateLimitError("Provider rate limit reached; retry later.")
    if isinstance(exc, TimeoutError) or "Timeout" in name or status == 408:
        return RequestTimeoutError(
            "Model request timed out; check server availability or increase request_timeout."
        )
    if isinstance(exc, ConnectionError) or "Connection" in name or status in (500, 502, 503, 504):
        return ProviderUnavailableError(
            "Provider unavailable; check the endpoint and model server."
        )
    if name == "UnsupportedParamsError":
        return CapabilityError(
            "Provider does not support a requested parameter or tool capability."
        )
    if status in (400, 404, 422):
        return ConfigurationError(
            "Provider rejected the request; check model, parameters and tool support."
        )
    return LLMError("Model request failed; check provider configuration.")
