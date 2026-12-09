"""Prompt files.

A prompt is a Markdown file in app/prompts/ with front matter, a `# system` section and a
`# user` section. `{{COMMON}}` is the shared rules block; other `{{names}}` are variables.
A line containing only `---block---` splits the system section into separate cacheable
blocks.

Any change to a prompt file must increment its `version`. The version is part of every cache
key and is recorded in llm_calls and pipeline_runs.config.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from app.llm.client import Prompt

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
COMMON_FILE = "common.md"
BLOCK_SEPARATOR = "---block---"
_VARIABLE = re.compile(r"\{\{(\w+)\}\}")
_SECTION = re.compile(r"^# (system|user)\s*$", re.MULTILINE)


class PromptError(Exception):
    pass


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    model_role: str
    max_tokens: int
    system: str
    user: str


def _split_front_matter(text: str, path: Path) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        raise PromptError(f"{path.name}: missing front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise PromptError(f"{path.name}: front matter is not closed")
    return yaml.safe_load(text[4:end]) or {}, text[end + 5 :]


@lru_cache
def common_rules() -> str:
    return (PROMPTS_DIR / COMMON_FILE).read_text(encoding="utf-8").strip()


@lru_cache
def load_template(name: str) -> PromptTemplate:
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"No prompt file for '{name}'")
    meta, body = _split_front_matter(path.read_text(encoding="utf-8"), path)
    parts = _SECTION.split(body)
    sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    missing = {"system", "user"} - sections.keys()
    if missing:
        raise PromptError(f"{path.name}: missing section(s) {sorted(missing)}")
    for key in ("name", "version", "model_role", "max_tokens"):
        if key not in meta:
            raise PromptError(f"{path.name}: front matter is missing '{key}'")
    if meta["name"] != name:
        raise PromptError(f"{path.name}: front matter name is '{meta['name']}'")
    return PromptTemplate(
        name=name,
        version=str(meta["version"]),
        model_role=str(meta["model_role"]),
        max_tokens=int(meta["max_tokens"]),
        system=sections["system"],
        user=sections["user"],
    )


def _substitute(template: str, variables: dict[str, str], name: str) -> str:
    """Single-pass substitution, so text inside a variable is never expanded again."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key == "COMMON":
            return common_rules()
        if key not in variables:
            raise PromptError(f"Prompt '{name}' needs a value for '{key}'")
        return variables[key]

    return _VARIABLE.sub(replace, template)


def render(name: str, **variables: str) -> Prompt:
    template = load_template(name)
    system = _substitute(template.system, variables, name)
    blocks = tuple(b.strip() for b in system.split(BLOCK_SEPARATOR) if b.strip())
    return Prompt(
        name=template.name,
        version=template.version,
        model_role=template.model_role,  # type: ignore[arg-type]
        max_tokens=template.max_tokens,
        system_blocks=blocks,
        user_text=_substitute(template.user, variables, name),
    )


def prompt_versions() -> dict[str, str]:
    """Every prompt's version, for the run's config snapshot."""
    versions = {}
    for path in sorted(PROMPTS_DIR.glob("*.md")):
        if path.name != COMMON_FILE:
            versions[path.stem] = load_template(path.stem).version
    return versions


def prompt_version(name: str) -> str:
    return load_template(name).version
