"""Application-level AI spend tracking and hard cap."""
from __future__ import annotations

from backend.org import db
from backend.org.config import settings


class SpendCapExceeded(RuntimeError):
    """Raised when a paid AI call would exceed the configured budget."""


def total_spend_usd() -> float:
    row = db.query_one("SELECT COALESCE(SUM(estimated_usd), 0) AS total FROM ai_spend")
    return float(row["total"] if row else 0.0)


def remaining_usd() -> float:
    return max(0.0, settings.spend_cap_usd - total_spend_usd())


def estimate_cost(provider: str, input_tokens: int, output_tokens: int) -> float:
    if provider == "mock":
        return 0.0
    if provider == "openai":
        inp, out = settings.openai_input_usd_per_m, settings.openai_output_usd_per_m
    else:
        inp, out = settings.gemini_input_usd_per_m, settings.gemini_output_usd_per_m
    return (input_tokens / 1_000_000.0) * inp + (output_tokens / 1_000_000.0) * out


def assert_budget_available(provider: str) -> None:
    if provider == "mock":
        return
    if total_spend_usd() >= settings.spend_cap_usd:
        raise SpendCapExceeded(
            f"AI spend cap reached (${settings.spend_cap_usd:.2f}). "
            "New paid AI calls are stopped. Raise AI_SPEND_CAP_USD or wait until the cap is reset."
        )


def record_usage(
    provider: str,
    model: str,
    purpose: str,
    input_tokens: int,
    output_tokens: int,
) -> float:
    cost = estimate_cost(provider, input_tokens, output_tokens)
    db.execute(
        """INSERT INTO ai_spend(created_at, provider, model, purpose, input_tokens, output_tokens, estimated_usd)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (db.now(), provider, model, purpose, int(input_tokens), int(output_tokens), cost),
    )
    return cost


def spend_status() -> dict:
    spent = total_spend_usd()
    cap = settings.spend_cap_usd
    return {
        "spent_usd": round(spent, 6),
        "cap_usd": cap,
        "remaining_usd": round(max(0.0, cap - spent), 6),
        "capped": spent >= cap and settings.ai_provider != "mock",
        "provider": settings.ai_provider,
        "model": settings.gemini_model if settings.ai_provider == "gemini" else (
            settings.openai_model if settings.ai_provider == "openai" else "mock"
        ),
    }
