"""The Anthropic Claude API provider.

Carried over from an earlier project, where the API details were checked against anthropic
SDK 2.14 on 2026-11-27. Re-check them against current provider documentation before a
live run. Three points that matter:

- The default models reject a forced `tool_choice`. The agent loop asks for the finish tool
  in the prompt instead (app/llm/service.py).
- Thinking is always on for these models and `max_tokens` caps thinking plus the answer, so
  each call adds `LLM_THINKING_HEADROOM_TOKENS` to the prompt's own max_tokens.
- A classifier can decline a request (`stop_reason == "refusal"`). Where the model supports
  it, the server-side fallback is requested; a decline that still comes back fails the unit.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

import anthropic

from app.config import Settings
from app.llm.client import (
    LLMError,
    LLMFatalError,
    ProviderRequest,
    ProviderResponse,
    StreamDelta,
    StreamEnd,
    StreamEvent,
    TransientLLMError,
    Usage,
)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
REQUEST_TIMEOUT_SECONDS = 600.0
EPHEMERAL = {"type": "ephemeral"}


def _system(blocks: tuple[str, ...]) -> list[dict[str, Any]]:
    """Text blocks, with a cache breakpoint on the last stable block (§13.5)."""
    system: list[dict[str, Any]] = [{"type": "text", "text": text} for text in blocks]
    if system:
        system[-1] = {**system[-1], "cache_control": EPHEMERAL}
    return system


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    value = exc.response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        # Credentials are resolved by the SDK (ANTHROPIC_API_KEY or a stored profile).
        # The SDK's own retries are off so that attempts are counted in one place (§13.6).
        key = settings.anthropic_api_key
        self._client = anthropic.Anthropic(
            api_key=key.get_secret_value() if key else None,
            max_retries=0,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        self._settings = settings

    def _params(self, request: ProviderRequest) -> dict[str, Any]:
        settings = self._settings
        output_config: dict[str, Any] = {}
        effort = settings.effort_for_role(request.model_role)
        if effort:
            output_config["effort"] = effort
        if request.schema is not None:
            output_config["format"] = {
                "type": "json_schema",
                "schema": anthropic.transform_schema(request.schema),
            }
        params: dict[str, Any] = {
            "model": request.model_id,
            "max_tokens": request.max_tokens + settings.llm_thinking_headroom_tokens,
            "system": _system(request.system_blocks),
            "messages": list(request.messages),
        }
        if output_config:
            params["output_config"] = output_config
        if request.tools:
            params["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                    "strict": True,
                }
                for tool in request.tools
            ]
        if request.cache_conversation:
            params["cache_control"] = EPHEMERAL  # earlier turns of the loop read from cache
        return params

    def _create(self, request: ProviderRequest) -> Any:
        params = self._params(request)
        # The fast model has no server-side fallback; adding the parameter there is an error.
        if self._settings.llm_refusal_fallback and request.model_role != "fast":
            return self._client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks="default", **params
            )
        return self._client.messages.create(**params)

    def send(self, request: ProviderRequest) -> ProviderResponse:
        with _mapped_errors():
            message = self._create(request)
        body = message.to_dict()
        return ProviderResponse(
            content=tuple(body.get("content") or ()),
            stop_reason=str(body.get("stop_reason")),
            usage=_usage(body.get("usage") or {}),
            model=str(body.get("model") or request.model_id),
        )

    def stream(self, request: ProviderRequest) -> Iterator[StreamEvent]:
        """Answer text as it is generated (chat). No server-side fallback here: a declined
        request ends the stream with stop_reason "refusal"."""
        params = self._params(request)
        with _mapped_errors(), self._client.messages.stream(**params) as stream:
            for text in stream.text_stream:
                yield StreamDelta(text)
            body = stream.get_final_message().to_dict()
        yield StreamEnd(
            stop_reason=str(body.get("stop_reason")),
            usage=_usage(cast(dict[str, Any], body.get("usage") or {})),
            model=str(body.get("model") or request.model_id),
        )


def _usage(usage: dict[str, Any]) -> Usage:
    return Usage(
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(usage.get("cache_creation_input_tokens") or 0),
    )


@contextmanager
def _mapped_errors() -> Iterator[None]:
    """Provider errors as this system's error types: transient ones are retried."""
    try:
        yield
    except anthropic.RateLimitError as exc:
        raise TransientLLMError(f"Rate limited: {exc.message}", _retry_after(exc)) from exc
    except anthropic.APITimeoutError as exc:
        raise TransientLLMError("The request timed out.") from exc
    except anthropic.APIConnectionError as exc:
        raise TransientLLMError(f"Connection error: {exc}") from exc
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise LLMFatalError(f"The provider rejected the credentials: {exc.message}") from exc
    except anthropic.APIStatusError as exc:
        if exc.status_code >= 500:
            raise TransientLLMError(
                f"Provider error {exc.status_code}: {exc.message}", _retry_after(exc)
            ) from exc
        raise LLMError(f"Provider rejected the request ({exc.status_code}): {exc.message}") from exc
