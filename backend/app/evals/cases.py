"""Golden eval cases: invented deals with what a good first look must and must not say.

A case is a directory under fixtures/:

    fixtures/<name>/case.yaml
    fixtures/<name>/<documents>          the deal's documents (.md, .txt, .pdf, .pptx)
    fixtures/<name>/script.yaml          scripted answers for fake mode (optional)

case.yaml:
    name: acme-robotics
    company: {domain: acme-robotics.example, name: Acme Robotics}
    documents: [{file: deck.md, kind: deck}]
    public_sources:                      # pages already in the shared cache, with facts
      - {url: ..., title: ..., text: ..., facts: [{field, value, quote}]}
    thesis: {...}                        # optional; the default thesis otherwise
    deep: true                           # also run deep research
    expect:
      fit_label: prioritize              # the triage label
      deep_fit_label: prioritize         # the deep memo's label (deep cases only)
      claims: [{match: ["2.0M", "ARR"], status: founder_reported}]
      conflicts: [["seed"]]              # each: words a conflicting claim must contain
      forbidden: ["400 enterprise"]      # must appear in no kept claim
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.schemas.firm_config import ThesisCriteria


class CaseError(Exception):
    pass


@dataclass(frozen=True)
class ExpectedClaim:
    match: tuple[str, ...]
    status: str | None = None


@dataclass(frozen=True)
class CaseDocument:
    path: Path
    kind: str


@dataclass(frozen=True)
class EvalCase:
    name: str
    directory: Path
    domain: str
    company_name: str
    documents: tuple[CaseDocument, ...]
    public_sources: tuple[dict[str, Any], ...] = ()
    thesis: ThesisCriteria | None = None
    deep: bool = False
    fit_label: str | None = None
    deep_fit_label: str | None = None
    claims: tuple[ExpectedClaim, ...] = ()
    conflicts: tuple[tuple[str, ...], ...] = ()
    forbidden: tuple[str, ...] = ()
    script_dir: Path | None = field(default=None)


def _strings(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value or ())


def load_case(directory: Path) -> EvalCase:
    path = directory / "case.yaml"
    if not path.is_file():
        raise CaseError(f"{directory.name}: no case.yaml")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    company = raw.get("company") or {}
    expect = raw.get("expect") or {}
    documents = []
    for item in raw.get("documents") or []:
        file = directory / str(item["file"])
        if not file.is_file() or directory not in file.resolve().parents:
            raise CaseError(f"{directory.name}: document {item['file']} is missing")
        documents.append(CaseDocument(file, str(item.get("kind", "deck"))))
    if not documents:
        raise CaseError(f"{directory.name}: a case needs at least one document")
    return EvalCase(
        name=str(raw.get("name") or directory.name),
        directory=directory,
        domain=str(company["domain"]),
        company_name=str(company.get("name") or company["domain"]),
        documents=tuple(documents),
        public_sources=tuple(raw.get("public_sources") or ()),
        thesis=ThesisCriteria.model_validate(raw["thesis"]) if raw.get("thesis") else None,
        deep=bool(raw.get("deep", False)),
        fit_label=expect.get("fit_label"),
        deep_fit_label=expect.get("deep_fit_label"),
        claims=tuple(
            ExpectedClaim(_strings(c.get("match")), c.get("status"))
            for c in expect.get("claims") or []
        ),
        conflicts=tuple(_strings(c) for c in expect.get("conflicts") or []),
        forbidden=_strings(expect.get("forbidden")),
        script_dir=directory if (directory / "script.yaml").is_file() else None,
    )


def load_suite(root: Path, only: str | None = None) -> list[EvalCase]:
    if not root.is_dir():
        raise CaseError(f"No fixtures directory at {root}")
    cases = [load_case(d) for d in sorted(root.iterdir()) if (d / "case.yaml").is_file()]
    if only:
        cases = [c for c in cases if c.name == only]
    if not cases:
        raise CaseError("No eval cases found.")
    return cases
