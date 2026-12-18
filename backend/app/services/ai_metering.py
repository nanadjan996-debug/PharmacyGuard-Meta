"""Record AI usage per pharmacy and estimate its cost."""
import json
import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.models.ai_usage import AiUsageEvent

logger = logging.getLogger(__name__)


def price_table() -> dict[str, tuple[float, float]]:
    """Model id -> (USD per million input tokens, USD per million output tokens)."""
    try:
        raw = json.loads(settings.AI_PRICES_USD_PER_MTOK or "{}")
        return {str(k): (float(v[0]), float(v[1])) for k, v in raw.items()}
    except (TypeError, ValueError, IndexError, KeyError):
        logger.error("AI_PRICES_USD_PER_MTOK is not valid JSON of {model: [input, output]}; costs unpriced.")
        return {}


def estimate_cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> float | None:
    """Estimated cost, or None when the model has no configured price."""
    prices = price_table().get(model_id)
    if prices is None:
        return None
    return round(input_tokens / 1_000_000 * prices[0] + output_tokens / 1_000_000 * prices[1], 6)


def record_ai_usage(
    db: Session,
    *,
    feature: str,
    provider: str,
    model_id: str | None,
    ai_status: str,
    input_tokens: int,
    output_tokens: int,
    actor_id: str | None,
) -> None:
    """
    Add a usage row to the current pharmacy's session. Committed with the caller's work.
    Metering must never break the clinical workflow, so failures are logged, not raised.
    """
    try:
        db.add(
            AiUsageEvent(
                feature=feature,
                provider=provider,
                model_id=(model_id or "unknown")[:120],
                ai_status=ai_status,
                input_tokens=max(int(input_tokens or 0), 0),
                output_tokens=max(int(output_tokens or 0), 0),
                actor_id=actor_id,
            )
        )
    except Exception:  # noqa: BLE001
        logger.error("Failed to record AI usage", exc_info=True)
