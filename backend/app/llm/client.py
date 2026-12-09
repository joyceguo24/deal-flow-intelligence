"""The LLM interface used by pipeline steps and chat.

Steps never import a provider SDK. They call `LLMClient.structured` for one schema-checked
answer, or `LLMClient.tool_loop` for the research agent. Chat uses `Provider.stream`.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

ModelRole = Literal["fast", "main", "judge"]


class LLMError(Exception):
    """A model call failed for good: the unit that made it fails."""


class TransientLLMError(LLMError):
    """A failure worth retrying: HTTP 429 or 5xx, a timeout, a dropped connection."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMFatalError(LLMError):
    """Not recoverable by retrying or by skipping a unit (bad credentials, no access).
    The stage and the run fail."""


class LLMOutputInvalid(LLMError):
    """The model's output did not match the schema, even after one repair attempt."""


class LLMStopped(LLMError):
    """The model stopped abnormally: it hit max_tokens or declined the request."""


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    model_role: ModelRole
    max_tokens: int
    system_blocks: tuple[str, ...]  # stable, cacheable content
    user_text: str  # per-unit content


@dataclass(frozen=True)
class ToolOutput:
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], ToolOutput]


@dataclass(frozen=True)
class ToolLoopResult:
    finish_args: dict[str, Any] | None  # None if the model never called the finish tool
    trace: tuple[dict[str, Any], ...]  # every tool call and a summary of its result
    steps_used: int
    budget_exhausted: bool


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class ProviderRequest:
    """One model call, in a provider-neutral shape."""

    kind: Literal["structured", "tools"]
    model_role: ModelRole
    model_id: str
    prompt_name: str
    prompt_version: str
    system_blocks: tuple[str, ...]
    messages: tuple[dict[str, Any], ...]
    max_tokens: int
    schema: type[BaseModel] | None = None
    tools: tuple[ToolSpec, ...] = ()
    cache_conversation: bool = False

    @property
    def user_text(self) -> str:
        """The text of the first user message (the unit's rendered input)."""
        first = self.messages[0]["content"] if self.messages else ""
        return first if isinstance(first, str) else str(first)


@dataclass(frozen=True)
class ProviderResponse:
    content: tuple[dict[str, Any], ...]  # content blocks as plain dicts
    stop_reason: str
    usage: Usage = field(default_factory=Usage)
    model: str = ""  # the model that actually answered

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text")

    @property
    def tool_uses(self) -> list[dict[str, Any]]:
        return [b for b in self.content if b.get("type") == "tool_use"]


@dataclass(frozen=True)
class StreamDelta:
    """A piece of streamed answer text."""

    text: str


@dataclass(frozen=True)
class StreamEnd:
    """The end of a stream, with the usage the provider reported."""

    stop_reason: str
    usage: Usage
    model: str


StreamEvent = StreamDelta | StreamEnd


class Provider(Protocol):
    """A model backend: the live API, recorded responses, or a scripted fake."""

    name: str

    def send(self, request: ProviderRequest) -> ProviderResponse: ...

    def stream(self, request: ProviderRequest) -> Iterator[StreamEvent]: ...


class LLMClient(Protocol):
    def structured[T: BaseModel](
        self,
        *,
        stage: str,
        unit_key: str,
        prompt: Prompt,
        schema: type[T],
        feedback: str | None = None,
    ) -> T:
        """One schema-constrained answer. `feedback` names what a previous attempt got
        wrong (a quote that was not found, a missing key) so the model can correct it."""

    def tool_loop(
        self,
        *,
        stage: str,
        unit_key: str,
        prompt: Prompt,
        tools: list[ToolSpec],
        finish_tool: str,
        max_steps: int,
        max_tokens_per_step: int,
    ) -> ToolLoopResult:
        """Run a bounded agent loop. The loop ends when `finish_tool` is called."""
