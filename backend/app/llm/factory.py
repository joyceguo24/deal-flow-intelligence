"""Choose the provider for LLM_MODE and build the client a run uses."""

import hashlib
import uuid
from collections.abc import Callable
from pathlib import Path

from app.config import Settings
from app.db import SessionFactory
from app.llm.client import LLMClient, Provider
from app.llm.fake_client import FakeProvider
from app.llm.pricing import load_prices
from app.llm.recording import RecordingProvider, ReplayProvider
from app.llm.service import PipelineLLMClient


def build_provider(settings: Settings) -> Provider:
    mode = settings.llm_mode
    if mode == "fake":
        script = None
        if settings.llm_script_dir is not None:
            from app.llm.scripted import load_script

            script = load_script(settings.llm_script_dir)
        return FakeProvider(script=script)
    if mode == "replay":
        return ReplayProvider(settings.llm_fixture_dir)
    if settings.llm_provider != "anthropic":
        raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
    from app.llm.anthropic_client import AnthropicProvider

    live = AnthropicProvider(settings)
    if mode == "record":
        return RecordingProvider(live, settings.llm_fixture_dir)
    return live


def _script_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*.yaml")):
        digest.update(str(path.relative_to(directory)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def models_snapshot(settings: Settings) -> dict[str, str]:
    """The model id per role, as recorded with a run and used in cache keys.

    In `fake` mode the id says so, and changes with the scripted answers. A hand-written
    answer must never be cached, or logged, under the name of a real model.
    """
    if settings.llm_mode == "fake":
        script = settings.llm_script_dir
        name = f"fake-{_script_digest(script)}" if script and script.is_dir() else "fake"
        return {"fast": name, "main": name, "judge": name}
    return {
        "fast": settings.llm_model_fast,
        "main": settings.llm_model_main,
        "judge": settings.llm_model_judge,
    }


def build_llm_client(
    settings: Settings,
    session_factory: SessionFactory,
    *,
    run_id: uuid.UUID | None,
    firm_id: uuid.UUID | None,
    models: dict[str, str] | None = None,
    provider: Provider | None = None,
    before_call: Callable[[], None] | None = None,
) -> LLMClient:
    return PipelineLLMClient(
        provider=provider or build_provider(settings),
        settings=settings,
        session_factory=session_factory,
        run_id=run_id,
        firm_id=firm_id,
        models=models or models_snapshot(settings),
        prices=load_prices(settings.models_config_path),
        before_call=before_call,
    )
