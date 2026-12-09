"""Per-call cost accounting. Prices live in config/models.yaml."""

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import yaml

from app.llm.client import Usage

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


@lru_cache
def load_prices(path: Path) -> dict[str, ModelPrice]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        model: ModelPrice(
            input=Decimal(str(row["input"])),
            output=Decimal(str(row["output"])),
            cache_read=Decimal(str(row["cache_read"])),
            cache_write=Decimal(str(row["cache_write"])),
        )
        for model, row in (raw.get("models") or {}).items()
    }


def cost_usd(prices: dict[str, ModelPrice], model: str, usage: Usage) -> Decimal | None:
    """Cost of one call, or None when the model has no price configured."""
    price = prices.get(model)
    if price is None:
        return None
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * price.cache_read
        + usage.cache_write_tokens * price.cache_write
    )
    return (total / MILLION).quantize(Decimal("0.00001"))
