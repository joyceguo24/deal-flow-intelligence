"""`record` and `replay` modes.

record: call the real provider and save each response, keyed by a hash of the request.
replay: serve saved responses and raise on a miss. Deterministic and free, for CI.
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.llm.client import (
    LLMError,
    Provider,
    ProviderRequest,
    ProviderResponse,
    StreamDelta,
    StreamEnd,
    StreamEvent,
    Usage,
)


def stable_hash(value: Any) -> str:
    """sha256 of the canonical JSON form of a value (sorted keys, no whitespace)."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def request_hash(request: ProviderRequest) -> str:
    """sha256 of the canonical JSON of model role, prompt name and version, system text,
    the conversation so far, and the schema or tool names."""
    return stable_hash(
        {
            "model_role": request.model_role,
            "prompt": request.prompt_name,
            "version": request.prompt_version,
            "system": list(request.system_blocks),
            "messages": list(request.messages),
            "schema": request.schema.__name__ if request.schema else None,
            "tools": [tool.name for tool in request.tools],
        }
    )


def _path(root: Path, request: ProviderRequest) -> Path:
    return root / request.prompt_name / f"{request_hash(request)}.json"


def _dump(request: ProviderRequest, response: ProviderResponse) -> dict[str, Any]:
    return {
        "prompt": request.prompt_name,
        "version": request.prompt_version,
        "model_role": request.model_role,
        "response": {
            "content": list(response.content),
            "stop_reason": response.stop_reason,
            "usage": asdict(response.usage),
            "model": response.model,
        },
    }


class RecordingProvider:
    def __init__(self, inner: Provider, root: Path) -> None:
        self._inner = inner
        self._root = root
        self.name = inner.name

    def send(self, request: ProviderRequest) -> ProviderResponse:
        response = self._inner.send(request)
        path = _path(self._root, request)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(_dump(request, response), indent=2, sort_keys=True), encoding="utf-8"
        )
        return response

    def stream(self, request: ProviderRequest) -> Iterator[StreamEvent]:
        pieces: list[str] = []
        for event in self._inner.stream(request):
            if isinstance(event, StreamDelta):
                pieces.append(event.text)
            else:
                self._save(request, "".join(pieces), event)
            yield event

    def _save(self, request: ProviderRequest, text: str, end: StreamEnd) -> None:
        response = ProviderResponse(
            content=({"type": "text", "text": text},),
            stop_reason=end.stop_reason,
            usage=end.usage,
            model=end.model,
        )
        path = _path(self._root, request)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(_dump(request, response), indent=2, sort_keys=True), encoding="utf-8"
        )


class ReplayProvider:
    name = "replay"

    def __init__(self, root: Path) -> None:
        self._root = root

    def send(self, request: ProviderRequest) -> ProviderResponse:
        path = _path(self._root, request)
        if not path.is_file():
            raise LLMError(
                f"No recorded response for prompt '{request.prompt_name}' "
                f"(hash {request_hash(request)[:12]}). Run with LLM_MODE=record to capture it."
            )
        saved = json.loads(path.read_text(encoding="utf-8"))["response"]
        return ProviderResponse(
            content=tuple(saved["content"]),
            stop_reason=saved["stop_reason"],
            usage=Usage(**saved.get("usage", {})),
            model=saved.get("model", ""),
        )

    def stream(self, request: ProviderRequest) -> Iterator[StreamEvent]:
        response = self.send(request)
        yield StreamDelta(response.text)
        yield StreamEnd(
            stop_reason=response.stop_reason, usage=response.usage, model=response.model
        )
