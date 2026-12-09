"""Scripted responses for `fake` mode: hand-written answers, matched to requests by prompt
name and by text the request contains.

These are NOT recordings of a model. They let the whole pipeline run with no network and no
cost: for tests, for the eval harness in CI, and for trying the product locally. What they
show is that the code around the model works; they say nothing about how well a model does.

A script directory holds YAML files:

    responses:
      - prompt: triage
        match: ["Acme Robotics"]             # every string must appear in the user text
        once: false                          # true: use this rule for one request only
        data: {key_facts: [{text: "...", citations: [{source: "{{D:Acme Robotics}}", ...}]}]}
      - prompt: research
        match: ["Acme Robotics"]
        steps:                               # one entry per model turn of the agent loop
          - [{name: search_sources, input: {query: "Acme ARR"}}]
          - [{name: finish, input: {...}}]

Placeholders stand for the short keys a prompt assigns at render time:

    {{D:text}}  the key (D1, S2, F3, K4 ...: any letter) of the first line `D<n> | ...` that
                contains the text, or failing that of the key line whose following lines
                (a passage's body) contain it
    {{L:text}}  the label of the first script line `[L7] ...` or `[S12.L07] ...` whose text
                contains the text

A rule can also answer for every key it did not mention, so a script does not have to list
each claim:

      - prompt: review
        data: {verdicts: [...]}
        rest: {into: verdicts, letter: C, field: claim, item: {supported: true, reason: checked}}

appends one `item` (with `field` set to the key) to `data[into]` for each `C<n> | ...` line of
the user text whose key appears nowhere in the resolved data.
"""

import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.llm.client import LLMError, ProviderRequest
from app.llm.fake_client import FakeReply

_PLACEHOLDER = re.compile(r"\{\{([A-Z]):([^}]+)\}\}")
_LINE_LABEL = re.compile(r"^\[((?:S\d+\.)?L\d+)\]\s*[^:]*:\s?(.*)$")


@dataclass(frozen=True)
class Rule:
    prompt: str
    match: tuple[str, ...] = ()
    data: dict[str, Any] | None = None
    steps: tuple[tuple[dict[str, Any], ...], ...] = ()
    text: str = ""
    once: bool = False
    rest: dict[str, Any] | None = None

    def matches(self, request: ProviderRequest, haystack: str) -> bool:
        return request.prompt_name == self.prompt and all(m.lower() in haystack for m in self.match)


def _text_of(content: Any) -> str:
    """All text in a message's content: plain strings, text blocks and tool results."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text_of(block) for block in content)
    if isinstance(content, dict) and content.get("type") in ("text", "tool_result"):
        return _text_of(content.get("text") or content.get("content") or "")
    return ""


def conversation_text(request: ProviderRequest) -> str:
    """Everything the model was shown: the system blocks (the firm thesis and template live
    there) and the conversation, including tool results."""
    messages = [_text_of(message.get("content")) for message in request.messages]
    return "\n".join([*request.system_blocks, *messages])


def _resolve_key(letter: str, needle: str, text: str) -> str | None:
    """Prefer a line with a field equal to the text, then a key line that contains it, then
    a key whose following lines (a passage's body) contain it."""
    header = re.compile(rf"^({letter}\d+) \|(.*)$")
    wanted = needle.lower()
    partial: str | None = None
    in_body: str | None = None
    current: str | None = None
    for raw in text.replace("[[", "").replace("]]", "").splitlines():
        match = header.match(raw.strip())
        if match is None:
            if in_body is None and current is not None and wanted in raw.lower():
                in_body = current
            continue
        current = match.group(1)
        rest = match.group(2).lower()
        if wanted in (field.strip() for field in rest.split("|")):
            return current
        if partial is None and wanted in rest:
            partial = current
    return partial or in_body


def _resolve_line(needle: str, text: str) -> str | None:
    for raw in text.splitlines():
        match = _LINE_LABEL.match(raw.strip())
        if match and needle.lower() in match.group(2).lower():
            return match.group(1)
    return None


def resolve(value: Any, text: str) -> Any:
    """Replace placeholders throughout a scripted value. Raises if one cannot be resolved."""
    if isinstance(value, dict):
        return {key: resolve(item, text) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [resolve(item, text) for item in value]
    if not isinstance(value, str):
        return value

    def replace(match: re.Match[str]) -> str:
        letter, needle = match.group(1), match.group(2).strip()
        found = _resolve_line(needle, text) if letter == "L" else _resolve_key(letter, needle, text)
        if found is None:
            raise LLMError(f"Scripted response: nothing in the prompt matches {match.group(0)}")
        return found

    return _PLACEHOLDER.sub(replace, value)


def _strings(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_strings(item) for item in value.values())) if value else set()
    if isinstance(value, list | tuple):
        return set().union(*(_strings(item) for item in value)) if value else set()
    return {value} if isinstance(value, str) else set()


def with_rest(data: dict[str, Any], rest: dict[str, Any] | None, user_text: str) -> dict[str, Any]:
    """Add one item for every key of the user text that the data does not mention."""
    if not rest:
        return data
    keys = re.findall(rf"^({rest['letter']}\d+) \|", user_text, flags=re.MULTILINE)
    mentioned = _strings(data)
    extra = [
        {rest["field"]: key, **dict(rest.get("item") or {})}
        for key in dict.fromkeys(keys)
        if key not in mentioned
    ]
    return {**data, rest["into"]: [*data.get(rest["into"], []), *extra]}


@dataclass
class ScriptedResponses:
    """A fake-provider script built from rules. The first rule that matches wins."""

    rules: Sequence[Rule]
    _used: set[int] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _pick(self, request: ProviderRequest, haystack: str) -> Rule | None:
        with self._lock:
            for index, rule in enumerate(self.rules):
                if index in self._used or not rule.matches(request, haystack):
                    continue
                if rule.once:
                    self._used.add(index)
                return rule
        return None

    def __call__(self, request: ProviderRequest) -> FakeReply | None:
        rule = self._pick(request, request.user_text.lower())
        if rule is None:
            return None
        text = conversation_text(request)
        if rule.steps:
            turn = sum(1 for message in request.messages if message.get("role") == "assistant")
            calls = rule.steps[min(turn, len(rule.steps) - 1)]
            return FakeReply(tool_calls=tuple(resolve(list(calls), text)))
        if rule.data is not None:
            data = resolve(rule.data, text)
            return FakeReply(data=with_rest(data, rule.rest, request.user_text))
        return FakeReply(text=rule.text)


def _rule(raw: dict[str, Any], source: Path) -> Rule:
    if "prompt" not in raw:
        raise ValueError(f"{source}: every response needs a 'prompt'")
    match = raw.get("match") or ()
    return Rule(
        prompt=str(raw["prompt"]),
        match=(match,) if isinstance(match, str) else tuple(match),
        data=raw.get("data"),
        steps=tuple(tuple(step) for step in raw.get("steps") or ()),
        text=str(raw.get("text") or ""),
        once=bool(raw.get("once", False)),
        rest=raw.get("rest"),
    )


def load_rules(directory: Path) -> list[Rule]:
    rules: list[Rule] = []
    for path in sorted(directory.rglob("*.yaml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        rules.extend(_rule(raw, path) for raw in document.get("responses") or ())
    return rules


def load_script(directory: Path) -> ScriptedResponses:
    return ScriptedResponses(load_rules(directory))
