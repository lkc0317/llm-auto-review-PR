"""Vendor-agnostic LLM cost estimation with DeepSeek Peak/Off-Peak & Cache Hit support."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class ModelPricing:
    input_miss_per_1m: float
    input_hit_per_1m: float
    output_per_1m: float
    supports_deepseek_off_peak: bool = False


# Prices in USD per 1M tokens (DeepSeek Peak rates; Off-Peak applies 50% discount)
MODEL_PRICING_TABLE: dict[str, ModelPricing] = {
    "deepseek-flash": ModelPricing(
        input_miss_per_1m=0.30,
        input_hit_per_1m=0.006,
        output_per_1m=1.20,
        supports_deepseek_off_peak=True,
    ),
    "deepseek-v4-pro": ModelPricing(
        input_miss_per_1m=1.32,
        input_hit_per_1m=0.044,
        output_per_1m=3.96,
        supports_deepseek_off_peak=True,
    ),
    "gpt-4o-mini": ModelPricing(
        input_miss_per_1m=0.15,
        input_hit_per_1m=0.075,
        output_per_1m=0.60,
    ),
    "gpt-4o": ModelPricing(
        input_miss_per_1m=2.50,
        input_hit_per_1m=1.25,
        output_per_1m=10.00,
    ),
}


def is_deepseek_off_peak(now_utc: datetime | None = None) -> bool:
    """Return True during DeepSeek Off-Peak hours (50% discount).

    Peak hours: Mon-Fri 01:00-04:00 UTC and 06:00-10:00 UTC.
    """
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    # Saturday (5) and Sunday (6) are always Off-Peak
    if dt.weekday() >= 5:
        return True

    hour = dt.hour
    is_peak = (1 <= hour < 4) or (6 <= hour < 10)
    return not is_peak


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
    now_utc: datetime | None = None,
) -> tuple[float | None, str]:
    """Estimate request cost in USD and return (cost, rate_note)."""
    key = model.strip().lower()
    pricing = MODEL_PRICING_TABLE.get(key)
    if pricing is None:
        return None, "custom/unknown model"

    cached = max(0, min(cached_input_tokens, input_tokens))
    uncached = max(0, input_tokens - cached)

    multiplier = 1.0
    note = "standard"
    if pricing.supports_deepseek_off_peak:
        if is_deepseek_off_peak(now_utc):
            multiplier = 0.5
            note = "off-peak -50%"
        else:
            note = "peak"

    cost = (
        (uncached / 1_000_000) * pricing.input_miss_per_1m
        + (cached / 1_000_000) * pricing.input_hit_per_1m
        + (max(0, output_tokens) / 1_000_000) * pricing.output_per_1m
    ) * multiplier

    return cost, note
