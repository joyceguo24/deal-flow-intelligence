"""The LLMClient used by the pipeline: validation, one repair attempt, retries, the agent
loop, and an llm_calls row (with the firm, tokens and cost) for every attempt.

The provider behind it can be the live API, recorded responses or a scripted fake; this
code is the same for all of them.
"""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError
from tenacity import RetryCallState, Retrying, retry_if_exception_type, stop_after_attempt

from app.config import Settings
from app.db import SessionFactory, session_scope
from app.llm.client import (
    LLMError,
    LLMOutputInvalid,
    LLMStopped,
    Prompt,
    Provider,
    ProviderRequest,
    ProviderResponse,
    ToolLoopResult,
    ToolOutput,
    ToolSpec,
    TransientLLMError,
)
from app.llm.pricing import ModelPrice, cost_usd
from app.log import get_logger
from app.models import LLMCall

log = get_logger("llm")

MAX_ATTEMPTS = 6
BACKOFF_CAP_SECONDS = 60.0
TRACE_RESULT_CHARS = 600
FINISH_NOW = (
    "You have used all of your tool calls. Call the {tool} tool now with your assessment "
    "based on what you have found so far. Do not call any other tool."
)
REPAIR_NOTE = (
    "\n\n<previous_output>\n{output}\n</previous_output>\n"
    "That output was not valid:\n{errors}\n"
    "Return the complete corrected output."
)


def _backoff(base: float):
    def wait(state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        retry_after = getattr(exc, "retry_after", None)
        if retry_after is not None:
            return min(float(retry_after), BACKOFF_CAP_SECONDS)
        # Exponential backoff with jitter derived from the attempt time (no shared RNG state).
        exponential = base * (2 ** (state.attempt_number - 1))
        jitter = (time.monotonic_ns() % 1000) / 1000 * base
        return min(exponential + jitter, BACKOFF_CAP_SECONDS)

    return wait


class PipelineLLMClient:
    def __init__(
        self,
        *,
        provider: Provider,
        settings: Settings,
        session_factory: SessionFactory,
        run_id: uuid.UUID | None,
        firm_id: uuid.UUID | None,
        models: dict[str, str],
        prices: dict[str, ModelPrice],
        before_call: Callable[[], None] | None = None,
    ) -> None:
        # Runs before every model call, retries excepted. A run uses it to stop on
        # cancellation, an exhausted budget or a lost job (app/pipeline/orchestrator.py).
        self._before_call = before_call
        self._firm_id = firm_id
        self._provider = provider
        self._settings = settings
        self._session_factory = session_factory
        self._run_id = run_id
        self._models = models
        self._prices = prices

    # --- structured calls -----------------------------------------------------------

    def structured[T: BaseModel](
        self,
        *,
        stage: str,
        unit_key: str,
        prompt: Prompt,
        schema: type[T],
        feedback: str | None = None,
    ) -> T:
        user_text = prompt.user_text if not feedback else f"{prompt.user_text}\n\n{feedback}"
        response = self._send(stage, unit_key, self._request(prompt, user_text, schema=schema))
        try:
            return self._parse(response, schema)
        except LLMOutputInvalid as first:
            self._log_invalid(stage, unit_key, prompt, str(first))
            repair = user_text + REPAIR_NOTE.format(output=response.text, errors=first)
            retry = self._send(stage, unit_key, self._request(prompt, repair, schema=schema))
            try:
                return self._parse(retry, schema)
            except LLMOutputInvalid as second:
                self._log_invalid(stage, unit_key, prompt, str(second))
                raise

    @staticmethod
    def _parse[T: BaseModel](response: ProviderResponse, schema: type[T]) -> T:
        try:
            return schema.model_validate(json.loads(response.text))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMOutputInvalid(str(exc)[:2000]) from exc

    # --- the agent loop -------------------------------------------------------------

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
        by_name = {tool.name: tool for tool in tools}
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt.user_text}]
        trace: list[dict[str, Any]] = []
        finished: dict[str, Any] | None = None
        steps = 0
        # One extra call past the budget, in which only the finish tool is honored.
        for step in range(max_steps + 1):
            over_budget = step == max_steps
            request = self._request(
                prompt,
                "",
                tools=tuple(tools),
                messages=tuple(messages),
                max_tokens=max_tokens_per_step,
            )
            response = self._send(stage, unit_key, request)
            steps += 1
            messages.append({"role": "assistant", "content": list(response.content)})
            if response.stop_reason != "tool_use":
                break
            results: list[dict[str, Any]] = []
            for block in response.tool_uses:
                allowed = not over_budget or block["name"] == finish_tool
                output = self._dispatch(by_name, block) if allowed else OVER_BUDGET
                trace.append(_trace_entry(step, block, output))
                results.append(_tool_result(block, output))
                if block["name"] == finish_tool and not output.is_error:
                    finished = dict(block.get("input") or {})
            if finished is not None or over_budget:
                break
            if step == max_steps - 1:
                results.append({"type": "text", "text": FINISH_NOW.format(tool=finish_tool)})
            messages.append({"role": "user", "content": results})
        return ToolLoopResult(
            finish_args=finished,
            trace=tuple(trace),
            steps_used=steps,
            budget_exhausted=steps > max_steps or (finished is None and steps >= max_steps),
        )

    @staticmethod
    def _dispatch(tools: dict[str, ToolSpec], block: dict[str, Any]) -> ToolOutput:
        tool = tools.get(block.get("name", ""))
        if tool is None:
            return ToolOutput(f"Unknown tool: {block.get('name')}", is_error=True)
        arguments = block.get("input")
        if not isinstance(arguments, dict):
            return ToolOutput("Tool input must be an object.", is_error=True)
        try:
            return tool.handler(arguments)
        except Exception as exc:  # a tool failure is reported to the model, not raised
            log.warning("tool_failed", tool=tool.name, error=str(exc))
            return ToolOutput(f"The tool failed: {exc}", is_error=True)

    # --- transport, retries and logging ----------------------------------------------

    def _request(
        self,
        prompt: Prompt,
        user_text: str,
        *,
        schema: type[BaseModel] | None = None,
        tools: tuple[ToolSpec, ...] = (),
        messages: tuple[dict[str, Any], ...] | None = None,
        max_tokens: int | None = None,
    ) -> ProviderRequest:
        return ProviderRequest(
            kind="tools" if tools else "structured",
            model_role=prompt.model_role,
            model_id=self._models[prompt.model_role],
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            system_blocks=prompt.system_blocks,
            messages=messages or ({"role": "user", "content": user_text},),
            max_tokens=max_tokens or prompt.max_tokens,
            schema=schema,
            tools=tools,
            cache_conversation=bool(tools),
        )

    def _send(self, stage: str, unit_key: str, request: ProviderRequest) -> ProviderResponse:
        if self._before_call is not None:
            self._before_call()
        retrying = Retrying(
            stop=stop_after_attempt(MAX_ATTEMPTS),
            wait=_backoff(self._settings.llm_retry_base_seconds),
            retry=retry_if_exception_type(TransientLLMError),
            reraise=True,
        )
        return retrying(self._attempt, stage, unit_key, request)

    def _attempt(self, stage: str, unit_key: str, request: ProviderRequest) -> ProviderResponse:
        started = time.perf_counter()
        try:
            response = self._provider.send(request)
        except LLMError as exc:
            self._log_call(stage, unit_key, request, None, started, "error", str(exc))
            raise
        if response.stop_reason not in ("end_turn", "tool_use"):
            error = f"The model stopped with stop_reason={response.stop_reason}."
            self._log_call(stage, unit_key, request, response, started, "error", error)
            raise LLMStopped(error)
        self._log_call(stage, unit_key, request, response, started, "ok", None)
        return response

    def _log_call(
        self,
        stage: str,
        unit_key: str,
        request: ProviderRequest,
        response: ProviderResponse | None,
        started: float,
        status: str,
        error: str | None,
    ) -> None:
        usage = response.usage if response else None
        model = (response.model if response else "") or request.model_id
        row = LLMCall(
            firm_id=self._firm_id,
            run_id=self._run_id,
            stage=stage,
            unit_key=unit_key,
            provider=self._provider.name,
            model=model,
            prompt_name=request.prompt_name,
            prompt_version=request.prompt_version,
            request=_request_log(request),
            response=_response_log(response) if response else None,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            cache_read_tokens=usage.cache_read_tokens if usage else None,
            cache_write_tokens=usage.cache_write_tokens if usage else None,
            cost_usd=cost_usd(self._prices, model, usage) if usage else None,
            latency_ms=round((time.perf_counter() - started) * 1000),
            status=status,
            error=error[:2000] if error else None,
        )
        with session_scope(self._session_factory) as db:
            db.add(row)

    def _log_invalid(self, stage: str, unit_key: str, prompt: Prompt, error: str) -> None:
        """Record that an answer failed schema validation."""
        with session_scope(self._session_factory) as db:
            db.add(
                LLMCall(
                    firm_id=self._firm_id,
                    run_id=self._run_id,
                    stage=stage,
                    unit_key=unit_key,
                    provider=self._provider.name,
                    model=self._models[prompt.model_role],
                    prompt_name=prompt.name,
                    prompt_version=prompt.version,
                    request={"note": "schema validation of the previous call"},
                    status="invalid_output",
                    error=error[:2000],
                )
            )


OVER_BUDGET = ToolOutput("The tool budget is used up. Call finish.", is_error=True)


def _tool_result(block: dict[str, Any], output: ToolOutput) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": block["id"],
        "content": output.content,
        "is_error": output.is_error,
    }


def _trace_entry(step: int, block: dict[str, Any], output: ToolOutput) -> dict[str, Any]:
    return {
        "step": step + 1,
        "tool": block.get("name"),
        "input": block.get("input"),
        "is_error": output.is_error,
        "result": output.content[:TRACE_RESULT_CHARS],
    }


def _request_log(request: ProviderRequest) -> dict[str, Any]:
    return {
        "kind": request.kind,
        "model_role": request.model_role,
        "max_tokens": request.max_tokens,
        "system": list(request.system_blocks),
        "messages": list(request.messages),
        "schema": request.schema.__name__ if request.schema else None,
        "tools": [t.name for t in request.tools],
    }


def _response_log(response: ProviderResponse) -> dict[str, Any]:
    return {
        "content": list(response.content),
        "stop_reason": response.stop_reason,
        "model": response.model,
    }
