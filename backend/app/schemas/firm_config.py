"""A firm's investment thesis and memo template. Both are versioned data, validated here."""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SECTION_KEY = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
STAGE_NAMES = ("pre_seed", "seed", "series_a", "series_b", "growth")


class CheckSize(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_usd: int = Field(ge=0)
    max_usd: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> "CheckSize":
        if self.max_usd < self.min_usd:
            raise ValueError("max_usd must be at least min_usd")
        return self


class ThesisCriteria(BaseModel):
    """What the firm invests in. Shown to the triage model and kept with every run."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=10, max_length=1000)
    stages: list[str] = Field(min_length=1, max_length=len(STAGE_NAMES))
    sectors: list[str] = Field(min_length=1, max_length=30)
    geographies: list[str] = Field(min_length=1, max_length=30)
    check_size: CheckSize
    must_haves: list[str] = Field(default_factory=list, max_length=20)
    deal_breakers: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("stages")
    @classmethod
    def _known_stages(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(STAGE_NAMES))
        if unknown:
            raise ValueError(f"unknown stage(s): {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    @field_validator("sectors", "geographies", "must_haves", "deal_breakers")
    @classmethod
    def _clean_items(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(item.split())[:200] for item in value]
        if any(not item for item in cleaned):
            raise ValueError("items must not be empty")
        return cleaned


class TemplateSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    title: str = Field(min_length=1, max_length=80)
    guidance: str = Field(min_length=1, max_length=600)

    @field_validator("key")
    @classmethod
    def _key_format(cls, value: str) -> str:
        if not SECTION_KEY.match(value):
            raise ValueError("key must be lower_snake_case, 2-40 characters")
        return value


class MemoTemplateSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[TemplateSection] = Field(min_length=1, max_length=15)

    @model_validator(mode="after")
    def _unique_keys(self) -> "MemoTemplateSpec":
        keys = [section.key for section in self.sections]
        if len(keys) != len(set(keys)):
            raise ValueError("section keys must be unique")
        return self


DEFAULT_THESIS = ThesisCriteria(
    summary="Seed and Series A business software companies with early revenue.",
    stages=["seed", "series_a"],
    sectors=["B2B software", "developer tools", "fintech infrastructure"],
    geographies=["North America", "Europe"],
    check_size=CheckSize(min_usd=500_000, max_usd=4_000_000),
    must_haves=["A technical founder on the team"],
    deal_breakers=["Consumer hardware", "Crypto token sales"],
)

DEFAULT_TEMPLATE = MemoTemplateSpec(
    sections=[
        TemplateSection(
            key="overview",
            title="Company overview",
            guidance="What the company does, for whom, stage, location and round being raised.",
        ),
        TemplateSection(
            key="team",
            title="Team",
            guidance="Founders and key hires: relevant experience, prior companies, gaps.",
        ),
        TemplateSection(
            key="market",
            title="Market",
            guidance="Who buys, how many of them, and how the market is changing.",
        ),
        TemplateSection(
            key="product",
            title="Product",
            guidance="What the product does today, what is differentiated, what is roadmap.",
        ),
        TemplateSection(
            key="traction",
            title="Traction and financials",
            guidance="Revenue, growth, customers, retention, burn and runway, as reported.",
        ),
        TemplateSection(
            key="competition",
            title="Competition",
            guidance="Named competitors and substitutes, and how this company differs.",
        ),
        TemplateSection(
            key="risks",
            title="Key risks",
            guidance="The main reasons this investment could fail.",
        ),
    ]
)
