"""Read-only chart data for the hot water panel.

Everything here is observational. It copies values that the coordinator has
already calculated and never feeds anything back into a decision.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .const import (
    ENABLED,
    HYGIENE_ENTITY,
    PRODUCTION_ACTIVE_THRESHOLD_W,
    PRODUCTION_ENTITY,
    TEMPERATURE_ENTITY,
)

# A snapshot older than this is not presented as a current forecast.
SNAPSHOT_MAX_AGE_SECONDS = 5 * 60


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and abs(number) != float("inf") else None


def _trace(steps: Any) -> list[dict[str, Any]]:
    return [
        {
            "start": _iso(step.start),
            "end": _iso(step.end),
            "temperature": round(step.temperature, 2),
            "heating": bool(step.heating),
        }
        for step in steps
    ]


def build_plan_snapshot(
    *,
    now: datetime,
    thresholds: Any,
    min_confidence: int,
    temperature: float | None,
    confidence: int,
    prices: Any,
    plan: Any,
    shadow: Any,
    output: Any,
    hold_until: datetime | None,
    price_unit: str | None,
) -> dict[str, Any]:
    """Return a JSON-safe copy of one completed hot water calculation."""
    ready = confidence >= min_confidence
    if temperature is None:
        forecast_reason = "temperature_unavailable"
    elif not prices.slots:
        forecast_reason = "prices_unavailable"
    elif not ready:
        forecast_reason = "insufficient_confidence"
    elif shadow is None or not shadow.optimized_trace:
        forecast_reason = "model_not_learned"
    else:
        forecast_reason = None
    forecast = None
    if forecast_reason is None:
        forecast = {
            "optimized": _trace(shadow.optimized_trace),
            "normal": _trace(shadow.normal_trace),
        }
    return {
        "generated_at": _iso(now),
        "thresholds": {
            "absolute_minimum": thresholds.absolute_minimum,
            "comfort_minimum": thresholds.comfort_minimum,
            "normal_target": thresholds.normal_target,
            "precharge_target": thresholds.precharge_target,
        },
        "min_confidence": min_confidence,
        "confidence": confidence,
        "learning_status": "ready" if ready else "learning",
        "temperature": temperature,
        "prices": [
            {"start": _iso(slot.start), "end": _iso(slot.end), "price": slot.price}
            for slot in prices.slots
        ],
        "current_price": _number(prices.current_price),
        "price_reason": prices.reason,
        "price_unit": price_unit if isinstance(price_unit, str) else None,
        "plan": {
            "status": plan.status,
            "reason": plan.reason,
            # A window is only shown once the planner trusts its own model.
            "next_charge": _iso(plan.next_charge) if ready else None,
            "charge_end": _iso(plan.charge_end) if ready else None,
            "planned_target": _number(plan.planned_target),
            "planning_deadline": _iso(plan.planning_deadline),
            "next_peak_start": _iso(plan.next_peak_start),
            "next_peak_end": _iso(plan.next_peak_end),
            "window_active_now": bool(plan.window_active_now),
        },
        "forecast": forecast,
        "forecast_reason": forecast_reason,
        "advisory": {
            "block": bool(output.block),
            "extra_hot_water": bool(output.extra_hot_water),
            "intent": output.intent,
            "reason": output.reason,
            "hold_until": _iso(hold_until) if output.block else None,
        },
    }


def plan_payload(
    runtime: Any, entry: Any, thresholds: Any, now: datetime
) -> dict[str, Any]:
    """Build the panel response from a PumpSteer entry's runtime data."""
    config = {**entry.data, **entry.options}
    base = {
        "entry_id": entry.entry_id,
        "enabled": config.get(ENABLED) is True,
        "production_threshold_w": PRODUCTION_ACTIVE_THRESHOLD_W,
        "sources": {
            "temperature": config.get(TEMPERATURE_ENTITY) or None,
            "production": config.get(PRODUCTION_ENTITY) or None,
            "hygiene": config.get(HYGIENE_ENTITY) or None,
            "price": config.get("electricity_price_entity") or None,
        },
        "thresholds": {
            "absolute_minimum": thresholds.absolute_minimum,
            "comfort_minimum": thresholds.comfort_minimum,
            "normal_target": thresholds.normal_target,
            "precharge_target": thresholds.precharge_target,
        },
    }
    if not base["enabled"]:
        return {**base, "available": False, "reason": "disabled"}
    coordinator = runtime.get("hot_water") if isinstance(runtime, dict) else None
    if coordinator is None:
        return {**base, "available": False, "reason": "not_running"}
    snapshot = getattr(coordinator, "chart_snapshot", None)
    data = getattr(coordinator, "data", None) or {}
    if data.get("status") == "fallback":
        # Paused or failed open: keep prices, never show an old forecast or plan.
        return {
            **base,
            "available": False,
            "reason": "fallback",
            "fallback_reason": data.get("reason"),
            "prices": (snapshot or {}).get("prices", []),
            "price_unit": (snapshot or {}).get("price_unit"),
        }
    if not snapshot:
        return {**base, "available": False, "reason": "no_data"}
    generated = datetime.fromisoformat(snapshot["generated_at"])
    age = (now - generated).total_seconds()
    stale = age < 0 or age > SNAPSHOT_MAX_AGE_SECONDS
    result = {**base, **snapshot, "available": True, "stale": stale}
    if stale:
        result["forecast"] = None
        result["forecast_reason"] = "stale"
    return result
