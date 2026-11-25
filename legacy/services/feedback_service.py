"""Persistence for actual outcomes used by future retraining jobs."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from config.constants import DEFAULT_OUTPUT_DIR

logger = logging.getLogger("supply_chain_genai_agent")


def record_outcome(
    order_id: str,
    recommended_action: str,
    actual_action: str,
    actual_delay_days: float,
    actual_cost_usd: float,
    predicted_cost_usd: float | None = None,
    notes: str = "",
    outcomes_path: Path | None = None,
) -> Path:
    """Append an actual outcome as JSONL for later model retraining."""
    destination = outcomes_path or (
        DEFAULT_OUTPUT_DIR / "outcomes" / "agent_outcomes.jsonl"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)

    cost_error = None
    if predicted_cost_usd is not None:
        try:
            cost_error = float(actual_cost_usd) - float(predicted_cost_usd)
        except (TypeError, ValueError):
            cost_error = None

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "order_id": order_id,
        "recommended_action": recommended_action,
        "actual_action": actual_action,
        "action_matched": recommended_action == actual_action,
        "actual_delay_days": float(actual_delay_days),
        "actual_cost_usd": float(actual_cost_usd),
        "predicted_cost_usd": predicted_cost_usd,
        "cost_error_usd": cost_error,
        "notes": notes,
    }
    with destination.open("a", encoding="utf-8") as file_handle:
        file_handle.write(json.dumps(record) + "\n")
    logger.info("[FEEDBACK] Recorded outcome for %s in %s", order_id, destination)
    return destination
