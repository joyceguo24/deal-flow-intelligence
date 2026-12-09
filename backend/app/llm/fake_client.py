"""`fake` mode: scripted or minimal schema-valid answers. No network, no cost.

A script is any callable that looks at the request and returns a reply, or None to fall
back to the minimal answer. Unit and integration tests pass their own script; the scripted
fixture responses in app/llm/scripted.py are another.
"""

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from app.llm.client import (
    ProviderRequest,
    ProviderResponse,
    StreamDelta,
    StreamEnd,
    StreamEvent,
    Usage,
)

CHARS_PER_TOKEN = 4
STREAM_PIECE_CHARS = 16


@dataclass(frozen=True)
class FakeReply:
    data: dict[str, Any] | None = None  # the answer to a structured call
    tool_calls: tuple[dict[str, Any], ...] = ()  # [{"name": ..., "input": {...}}]
    text: str = ""
    stop_reason: str | None = None  # override, e.g. "max_tokens" or "refusal"


Script = Callable[[ProviderRequest], FakeReply | None]


def minimal_value(annotation: Any) -> Any:
    """The smallest value that satisfies a type annotation."""
    origin = get_origin(annotation)
    if origin in (Union, UnionType):
        options = get_args(annotation)
        return None if NoneType in options else minimal_value(options[0])
    if origin is Literal:
        return get_args(annotation)[0]
    if origin in (list, tuple, set):
        return []
    if origin is dict:
        return {}
    if isinstance(annotation, type):
        if issubclass(annotation, BaseModel):
            return minimal_instance(annotation)
        if annotation is bool:
            return False
        if annotation in (int, float):
            return 0
        if annotation is str:
            return ""
    return None


def minimal_instance(schema: type[BaseModel]) -> dict[str, Any]:
    return {name: minimal_value(f.annotation) for name, f in schema.model_fields.items()}


def minimal_from_json_schema(schema: dict[str, Any]) -> Any:
    """The smallest value that satisfies a JSON schema (for tool inputs)."""
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        options = schema["anyOf"]
        if any(o.get("type") == "null" for o in options):
            return None
        return minimal_from_json_schema(options[0])
    kind = schema.get("type")
    if kind == "object":
        properties = schema.get("properties", {})
        return {k: minimal_from_json_schema(properties[k]) for k in schema.get("required", [])}
    defaults: dict[str, Any] = {"string": "", "array": [], "boolean": False, "integer": 0}
    return defaults.get(str(kind), 0 if kind == "number" else None)


def _tokens(*parts: Any) -> int:
    return sum(len(json.dumps(p, default=str)) for p in parts) // CHARS_PER_TOKEN


@dataclass
class FakeProvider:
    script: Script | None = None
    name: str = "fake"
    requests: list[ProviderRequest] = field(default_factory=list)  # for assertions in tests

    def send(self, request: ProviderRequest) -> ProviderResponse:
        self.requests.append(request)
        reply = (self.script(request) if self.script else None) or self._default(request)
        content, stop = self._content(request, reply)
        return ProviderResponse(
            content=content,
            stop_reason=reply.stop_reason or stop,
            usage=Usage(
                input_tokens=_tokens(request.system_blocks, request.messages),
                output_tokens=_tokens(content),
            ),
            model="fake",
        )

    def stream(self, request: ProviderRequest) -> Iterator[StreamEvent]:
        """The scripted answer's text, in small pieces."""
        response = self.send(request)
        text = response.text
        for start in range(0, len(text), STREAM_PIECE_CHARS):
            yield StreamDelta(text[start : start + STREAM_PIECE_CHARS])
        yield StreamEnd(stop_reason=response.stop_reason, usage=response.usage, model="fake")

    @staticmethod
    def _default(request: ProviderRequest) -> FakeReply:
        if request.schema is not None:
            return FakeReply(data=minimal_instance(request.schema))
        finish = next((t for t in request.tools if t.name == "finish"), None)
        if finish is None:
            return FakeReply(text="Nothing to do.")
        arguments = minimal_from_json_schema(finish.input_schema)
        return FakeReply(tool_calls=({"name": "finish", "input": arguments},))

    @staticmethod
    def _content(
        request: ProviderRequest, reply: FakeReply
    ) -> tuple[tuple[dict[str, Any], ...], str]:
        if reply.tool_calls:
            prior = sum(
                1
                for message in request.messages
                if isinstance(message.get("content"), list)
                for block in message["content"]
                if block.get("type") == "tool_use"
            )
            blocks = tuple(
                {
                    "type": "tool_use",
                    "id": f"toolu_fake_{prior + i + 1:04d}",
                    "name": call["name"],
                    "input": call.get("input", {}),
                }
                for i, call in enumerate(reply.tool_calls)
            )
            return blocks, "tool_use"
        text = json.dumps(reply.data) if reply.data is not None else reply.text
        return ({"type": "text", "text": text},), "end_turn"
