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

from .safety import ABSOLUTE_MAX_HOLD_HOURS
from .thermal_model import (
    REQUIRED_PASSIVE_HOURS,
    REQUIRED_RUNS,
    VALIDATION_BAD_ERROR_C,
    VALIDATION_GOOD_ERROR_C,
    _validation_factor,
)
from .usage_model import WEEKDAY_CONFIDENCE_DAYS, WEEKEND_CONFIDENCE_DAYS

# A snapshot older than this is not presented as a current forecast.
SNAPSHOT_MAX_AGE_SECONDS = 5 * 60
# Display limit for the diagnostics block only. It is unrelated to the
# 90-second validity of an advisory request, which the coordinator owns and
# which is reported separately as ``request_validity_seconds``.
DIAGNOSTICS_MAX_AGE_SECONDS = SNAPSHOT_MAX_AGE_SECONDS
DIAGNOSTICS_SCHEMA_VERSION = 1


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and abs(number) != float("inf") else None


def _rounded(value: Any, digits: int) -> float | None:
    number = _number(value)
    return None if number is None else round(number, digits)


def _epoch_iso(value: Any) -> str | None:
    number = _number(value)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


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
            # Direct ON/OFF control only; None in the heat pump modes.
            "heating_requested": _flag(getattr(output, "heating_requested", None)),
            "intent": output.intent,
            "reason": output.reason,
            "hold_until": _iso(hold_until)
            if output.block
            or (
                getattr(output, "heating_requested", None) is False
                and output.intent == "hold"
            )
            else None,
        },
    }


def _thermal_section(thermal: Any) -> dict[str, Any] | None:
    """Explain the tank model, including what limits its confidence."""
    if thermal is None:
        return None
    runs = int(thermal.passive_segment_count)
    passive_hours = _number(thermal.passive_hours) or 0.0
    error = _number(thermal.validation_error_c)
    hours_factor = min(1.0, passive_hours / REQUIRED_PASSIVE_HOURS)
    runs_factor = min(1.0, runs / REQUIRED_RUNS)
    validation_factor = _validation_factor(error) if error is not None else 1.0
    limited_by: list[str] = []
    if runs == 0:
        limited_by.append("no_passive_runs")
    else:
        base = min(hours_factor, runs_factor)
        if base < 1.0 and hours_factor == base:
            limited_by.append("passive_hours")
        if base < 1.0 and runs_factor == base:
            limited_by.append("passive_runs")
        if validation_factor < 1.0:
            limited_by.append("validation_error")
    return {
        "loss_model": _text(thermal.loss_model),
        # Learned values do not depend on the current tank temperature.
        "learned": {
            "passive_loss_c_per_hour": _rounded(thermal.passive_loss_c_per_hour, 3),
            "loss_coefficient_per_hour": _rounded(thermal.loss_coefficient_per_hour, 4),
            "ambient_estimate_c": _rounded(thermal.ambient_estimate_c, 2),
        },
        # With the Newton model this is recalculated from the current
        # temperature every cycle, so it is not a learned value.
        "effective_loss_c_per_hour": _rounded(thermal.standby_loss_c_per_hour, 3),
        "heating_rate_c_per_hour": _rounded(thermal.heating_rate_c_per_hour, 2),
        "projected_temperature_1h": _rounded(thermal.projected_temperature_1h, 2),
        "minutes_to_comfort": _rounded(thermal.minutes_to_comfort, 1),
        "loss_confidence": int(thermal.loss_confidence),
        "heating_confidence": int(thermal.heating_confidence),
        "confidence_factors": {
            "passive_hours": [round(passive_hours, 2), REQUIRED_PASSIVE_HOURS],
            "passive_runs": [runs, REQUIRED_RUNS],
            "validation_error_c": [
                _rounded(error, 3),
                VALIDATION_GOOD_ERROR_C,
                VALIDATION_BAD_ERROR_C,
            ],
            "hours_factor": round(hours_factor, 3),
            "runs_factor": round(runs_factor, 3),
            "validation_factor": round(validation_factor, 3),
        },
        "limited_by": limited_by,
        "observation_count": int(thermal.observation_count),
        "observation_hours": _rounded(thermal.observation_hours, 2),
        "passive_segment_count": runs,
        "heating_segment_count": int(thermal.heating_segment_count),
    }


def _usage_section(usage: Any, demand: Any) -> dict[str, Any] | None:
    if usage is None:
        return None
    return {
        # Confidence counts observed days of this day type, not forecast skill.
        "confidence": int(usage.confidence),
        "confidence_basis": "observed_days",
        "required_days": (
            WEEKEND_CONFIDENCE_DAYS
            if usage.profile_day_type == "weekend"
            else WEEKDAY_CONFIDENCE_DAYS
        ),
        "profile_day_type": _text(usage.profile_day_type),
        "relevant_observed_days": int(usage.relevant_observed_days),
        "observed_days": int(usage.observed_days),
        "event_count": int(usage.event_count),
        "direct_event_count": int(usage.direct_event_count),
        "recovery_event_count": int(usage.recovery_event_count),
        "usage_detected": bool(usage.usage_detected),
        "usage_probability_next_6h": _rounded(usage.usage_probability_next_6h, 1),
        "expected_usage_drop_next_6h": _rounded(usage.expected_usage_drop_next_6h, 2),
        "next_expected_usage": _iso(usage.next_expected_usage),
        "demand_level": _text(usage.demand_level),
        "demand": (
            {
                "backend": _text(demand.backend),
                "confidence": int(demand.confidence),
                "peak_probability": _rounded(demand.peak_probability, 3),
                "expected_drop_c": _rounded(demand.expected_drop_c, 2),
            }
            if demand is not None
            else None
        ),
    }


def _margin_section(autonomy: Any, margin: Any) -> dict[str, Any] | None:
    if margin is None:
        return None
    return {
        "minutes": _rounded(margin.minutes, 1),
        "confidence": int(margin.confidence),
        "source": _text(margin.source),
        "reason": _text(margin.reason),
        "usage_adjusted": bool(margin.usage_adjusted),
        "usage_confidence": int(margin.usage_confidence),
        "autonomy": (
            {
                "basis": _text(autonomy.basis),
                "demand_adjusted": bool(autonomy.demand_adjusted),
                "passive_minutes": _rounded(autonomy.passive_minutes, 1),
                "predicted_minutes": _rounded(autonomy.predicted_minutes, 1),
                "predicted_temperature_6h": _rounded(
                    autonomy.predicted_temperature_6h, 2
                ),
            }
            if autonomy is not None
            else None
        ),
    }


def _price_section(prices: Any, plan: Any, shadow: Any) -> dict[str, Any] | None:
    if prices is None and plan is None:
        return None
    source = None
    if prices is not None:
        source = {
            "reason": _text(prices.reason),
            "slot_count": len(prices.slots),
            "current_price": _number(prices.current_price),
        }
    planner = None
    if plan is not None:
        peak_detected = plan.next_peak_start is not None
        planner = {
            "status": _text(plan.status),
            "reason": _text(plan.reason),
            "next_charge": _iso(plan.next_charge),
            "charge_end": _iso(plan.charge_end),
            "window_active_now": bool(plan.window_active_now),
            "selected_price": _number(plan.selected_price),
            "current_price": _number(plan.current_price),
            "savings_vs_current": _number(plan.savings_vs_current),
            "planned_target": _number(plan.planned_target),
            "expected_charge_minutes": _rounded(plan.expected_charge_minutes, 1),
            "planning_deadline": _iso(plan.planning_deadline),
            "confidence": int(plan.confidence),
            "peak": {
                "detected": peak_detected,
                "start": _iso(plan.next_peak_start),
                "end": _iso(plan.next_peak_end),
                "price": _number(plan.next_peak_price),
                # Checked against the selected window itself; None when
                # there is no peak or no window to compare.
                "selected_window_excludes_peak": _window_excludes_peak(plan),
            },
        }
    return {
        "source": source,
        "planner": planner,
        # Relative shadow-simulation estimate, not a measured saving.
        "estimated_saving_percent": _rounded(
            shadow.saving_percent if shadow is not None else None, 1
        ),
    }


def _window_excludes_peak(plan: Any) -> bool | None:
    start, end = plan.next_charge, plan.charge_end
    peak_start, peak_end = plan.next_peak_start, plan.next_peak_end
    if None in (start, end, peak_start, peak_end):
        return None
    return end <= peak_start or start >= peak_end


def _age_seconds(reported: Any, now: datetime) -> float | None:
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return None
    return round(now.timestamp() - reported.timestamp(), 1)


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _request_kind(published: dict[str, Any]) -> str:
    heating = published.get("heating_requested")
    if isinstance(heating, bool):
        # Direct control: OFF is the decision that needs a request lease.
        return "heating_on" if heating else "heating_off"
    block = bool(published.get("block"))
    extra = bool(published.get("extra_hot_water"))
    if block and extra:
        return "conflict"
    if block:
        return "block"
    if extra:
        return "extra_hot_water"
    return "none"


# Published intents that are price optimisation, read from the decision the
# backend already made. ``heat`` counts only when the price window chose it.
_PRICE_WAIT_INTENTS = frozenset({"hold"})
_PREHEAT_INTENTS = frozenset({"precharge", "boost"})
_ECONOMIC_HEAT_REASON = "selected_price_window_active"


def _optimization(published: dict[str, Any], guarded: Any) -> dict[str, Any]:
    intent = published.get("control_intent")
    kind = None
    if published.get("status") != "fallback":
        if intent in _PRICE_WAIT_INTENTS:
            kind = "price_wait"
        elif intent in _PREHEAT_INTENTS:
            kind = "economic_preheat"
        elif (
            intent == "heat"
            and getattr(guarded, "intent", None) == "heat"
            and getattr(guarded, "reason", None) == _ECONOMIC_HEAT_REASON
        ):
            kind = "economic_charge"
    return {"active": kind is not None, "kind": kind}


def _step(
    trace: list[dict[str, Any]],
    stage: str,
    intent: str | None,
    reason: str | None,
    previous: tuple[str | None, str | None] | None,
    **extra: Any,
) -> tuple[str | None, str | None]:
    """Append one decision stage and report whether it changed the decision."""
    changed_intent = previous is not None and intent != previous[0]
    changed_reason = previous is not None and reason != previous[1]
    trace.append(
        {
            "stage": stage,
            "intent": intent,
            "reason": reason,
            "changed_intent": changed_intent,
            "changed_reason": changed_reason,
            **extra,
        }
    )
    return intent, reason


def _decision_trace(
    calc: dict[str, Any], published: dict[str, Any]
) -> list[dict[str, Any]]:
    """Order the cycle's stored results exactly as the coordinator ran them."""
    trace: list[dict[str, Any]] = []
    get = calc.get
    if "temperature_reason" in calc:
        trace.append(
            {
                "stage": "input_validation",
                "reason": get("temperature_reason"),
                "production_reason": get("production_reason"),
                "hygiene_status": get("hygiene_status"),
                "hygiene_reason": get("hygiene_reason"),
            }
        )
    if (thermal := get("thermal")) is not None:
        trace.append(
            {
                "stage": "thermal_learning",
                "reason": "observation_added"
                if get("thermal_added")
                else "no_new_observation",
                "loss_confidence": int(thermal.loss_confidence),
            }
        )
    if (usage := get("usage")) is not None:
        trace.append(
            {
                "stage": "usage_learning",
                "reason": "observation_added"
                if get("usage_added")
                else "no_new_observation",
                "usage_confidence": int(usage.confidence),
            }
        )
    if (margin := get("margin")) is not None:
        trace.append(
            {
                "stage": "autonomy_margin",
                "reason": _text(margin.reason),
                "minutes": _rounded(margin.minutes, 1),
            }
        )
    if (plan := get("plan")) is not None:
        trace.append(
            {
                "stage": "price_planning",
                "status": _text(plan.status),
                "reason": _text(plan.reason),
                "source_reason": _text(getattr(get("prices"), "reason", None)),
            }
        )
    if (classified := get("classification")) is not None:
        trace.append(
            {
                "stage": "temperature_classification",
                "classification": classified.classification,
                "reason": classified.reason,
                "request": classified.request,
                "force_request": classified.force_request,
                "allowed": classified.allowed,
            }
        )
    if (guarded := get("guarded_classification")) is not None:
        trace.append(
            {
                "stage": "confidence_guard",
                "classification": guarded.classification,
                "reason": guarded.reason,
                "allowed": guarded.allowed,
                "changed_classification": guarded != classified,
            }
        )
    previous: tuple[str | None, str | None] | None = None
    if (horizon := get("horizon")) is not None:
        previous = _step(
            trace,
            "horizon",
            horizon.intent,
            horizon.reason,
            None,
            demand_risk=_rounded(getattr(horizon, "demand_risk", None), 3),
        )
    if (vetoed := get("vetoed")) is not None:
        shadow = get("shadow")
        previous = _step(
            trace,
            "shadow",
            vetoed.intent,
            vetoed.reason,
            previous,
            simulated=shadow is not None,
            veto=bool(get("shadow_veto")),
            optimized_min_temperature=_rounded(
                shadow.optimized.min_temperature if shadow else None, 2
            ),
            normal_min_temperature=_rounded(
                shadow.normal.min_temperature if shadow else None, 2
            ),
        )
    if (guarded_horizon := get("guarded")) is not None:
        previous = _step(
            trace,
            "input_guard",
            guarded_horizon.intent,
            guarded_horizon.reason,
            previous,
        )
    if (supervised := get("supervised")) is not None:
        previous = _step(
            trace,
            "safety_supervisor",
            supervised.intent,
            supervised.reason,
            previous,
            overridden=bool(supervised.overridden),
            force_latched=bool(supervised.force_latched),
            warnings=list(supervised.warnings),
        )
    if (charge := get("charge")) is not None:
        previous = _step(
            trace,
            "charge_controller",
            charge.intent,
            charge.reason,
            previous,
            assist=bool(charge.assist),
            target=_number(charge.target),
            hold_reset=bool(get("hold_reset")),
        )
    if (output := get("output")) is not None:
        previous = _step(
            trace,
            "arbitration",
            output.intent,
            output.reason,
            previous,
            status=output.status,
            block=bool(output.block),
            extra_hot_water=bool(output.extra_hot_water),
            heating_requested=_flag(getattr(output, "heating_requested", None)),
        )
    # A fallback publishes no control intent; it always allows normal production.
    final_intent = published.get("control_intent") or "normal"
    _step(
        trace,
        "finalize",
        final_intent,
        _text(published.get("reason")),
        previous,
        status=_text(published.get("status")),
        valid_until=_text(published.get("valid_until")),
    )
    return trace


def build_diagnostics(
    *,
    calculation: dict[str, Any] | None,
    published: dict[str, Any],
    generation: int,
    now: datetime,
    control_mode: str,
    control_strategy: str | None = None,
) -> dict[str, Any]:
    """Return a JSON-safe explanation of exactly one published decision.

    ``calculation`` holds references to results the coordinator already
    computed in that cycle. Nothing here recalculates or feeds back.
    """
    calc = calculation or {}
    get = calc.get
    trace = _decision_trace(calc, published)
    stages = [step["stage"] for step in trace]
    origin = "horizon" if "horizon" in stages else "finalize"
    intent_changes = [step["stage"] for step in trace if step.get("changed_intent")]
    any_changes = [
        step["stage"]
        for step in trace
        if step.get("changed_intent") or step.get("changed_reason")
    ]
    # The stage that last rewrote the published intent or reason.
    decision_stage = any_changes[-1] if any_changes else origin
    intent_stage = intent_changes[-1] if intent_changes else origin
    report_age = _age_seconds(get("temperature_reported"), now)
    thresholds = get("thresholds")
    horizon = get("horizon")
    safety_state = get("safety_state") or {}
    charge_state = get("charge_state") or {}
    supervised = get("supervised")
    startup_until = get("startup_block_until")
    thermal = get("thermal")
    return {
        "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
        "generation": generation,
        "generated_at": _iso(now),
        # Ties this block to the published decision it explains.
        "decision_timestamp": _text(published.get("decision_timestamp")),
        "calculated": "output" in calc,
        # False for every fallback, so an earlier or replaced calculation is
        # never presented as the current plan.
        "plan_valid": "output" in calc and published.get("status") != "fallback",
        "discarded_by_finalize": _text(get("discarded_by_finalize")),
        "validity": {
            "diagnostics_max_age_seconds": DIAGNOSTICS_MAX_AGE_SECONDS,
            "request_validity_seconds": _number(get("request_validity_seconds")),
            "request_valid_until": _text(published.get("valid_until")),
        },
        "limits": (
            {
                "absolute_minimum": _number(thresholds.absolute_minimum),
                "comfort_minimum": _number(thresholds.comfort_minimum),
                "normal_target": _number(thresholds.normal_target),
                "precharge_target": _number(thresholds.precharge_target),
                "minimum_confidence": _number(get("min_confidence")),
                **{
                    key: _number(value)
                    for key, value in (get("input_limits") or {}).items()
                },
            }
            if thresholds is not None
            else None
        ),
        "demand_risk": _rounded(getattr(horizon, "demand_risk", None), 3),
        "equipment": {
            "control_mode": control_mode,
            # How the advisory signals are meant to be used (option value).
            "control_strategy": control_strategy,
            "levers": {},
            "production_signal_configured": bool(get("production_configured")),
            "hygiene_signal_configured": get("hygiene_reason")
            not in (
                None,
                "not_configured",
            ),
        },
        "inputs": (
            {
                "temperature": {
                    "value": _number(get("temperature")),
                    "reason": _text(get("temperature_reason")),
                    # last_reported age; a sensor can report often while its
                    # value has not changed (stale_changed).
                    "report_age_seconds": report_age,
                    "changed_age_seconds": _age_seconds(
                        get("temperature_changed"), now
                    ),
                },
                "production": {
                    "value": get("producing")
                    if isinstance(get("producing"), bool)
                    else None,
                    "reason": _text(get("production_reason")),
                    "report_age_seconds": _age_seconds(get("production_reported"), now),
                    "reporting_mode": _text(get("production_reporting_mode")),
                },
                "hygiene": {
                    "status": _text(get("hygiene_status")),
                    "reason": _text(get("hygiene_reason")),
                    "report_age_seconds": _age_seconds(get("hygiene_reported"), now),
                },
            }
            if "temperature_reason" in calc
            else None
        ),
        "thermal": _thermal_section(thermal),
        "usage": _usage_section(get("usage"), get("demand")),
        "margin": _margin_section(get("autonomy"), get("margin")),
        "price": _price_section(get("prices"), get("plan"), get("shadow")),
        "trace": trace,
        "decision_stage": decision_stage,
        "intent_stage": intent_stage,
        "safety": (
            {
                "force_latched": bool(safety_state.get("force_latched")),
                "hold_minutes": _rounded(supervised.hold_minutes, 1),
                "max_hold_hours": _number(get("max_hold_hours")),
                "absolute_max_hold_hours": ABSOLUTE_MAX_HOLD_HOURS,
                "hold_since": _epoch_iso(safety_state.get("hold_since")),
                "hold_counted_since": _epoch_iso(
                    safety_state.get("hold_counted_since")
                ),
                "hold_released_since": _epoch_iso(
                    safety_state.get("hold_released_since")
                ),
                "hold_lockout_until": _epoch_iso(
                    safety_state.get("hold_lockout_until")
                ),
                "below_comfort_since": _epoch_iso(
                    safety_state.get("below_comfort_since")
                ),
                "startup_verification_until": _epoch_iso(startup_until),
                "startup_verification_active": _number(startup_until) is not None
                and now.timestamp() < startup_until,
                "warnings": list(supervised.warnings),
            }
            if supervised is not None
            else None
        ),
        "charge": (
            {
                "active_intent": _text(charge_state.get("intent")),
                "target": _number(charge_state.get("target")),
                "since": _epoch_iso(charge_state.get("since")),
                "assist": bool(charge_state.get("assist")),
                "planned": bool(charge_state.get("planned")),
                "warmed": bool(charge_state.get("warmed")),
                "given_up": bool(charge_state.get("given_up")),
                "pump_starts_on_its_own": charge_state.get("pump_starts_on_its_own"),
                "self_start_history": list(
                    charge_state.get("self_start_history") or []
                ),
                "start_delay_minutes": _rounded(get("start_delay_minutes"), 1),
                "assist_after_minutes": _rounded(get("assist_after_minutes"), 1),
                "assist_planned": bool(get("assist_planned")),
            }
            if charge_state
            else None
        ),
        "optimization": _optimization(published, get("guarded")),
        "output": {
            "decision": {
                "intent": published.get("control_intent") or "normal",
                "status": _text(published.get("status")),
                "reason": _text(published.get("reason")),
            },
            "requested": {
                "kind": _request_kind(published),
                "block": bool(published.get("block")),
                "extra_hot_water": bool(published.get("extra_hot_water")),
                "heating_requested": _flag(published.get("heating_requested")),
                "valid_until": _text(published.get("valid_until")),
            },
            # No actuator exists: nothing is sent, read back or confirmed.
            "command": None,
            "readback": None,
            "observed_production": published.get("production_active")
            if isinstance(published.get("production_active"), bool)
            else None,
            "physical_control": "not_confirmed",
        },
    }


def _current_diagnostics(
    coordinator: Any, data: dict[str, Any], now: datetime
) -> tuple[dict[str, Any] | None, str | None]:
    """Return diagnostics only if they explain the decision published now."""
    diagnostics = getattr(coordinator, "diagnostics", None)
    if not isinstance(diagnostics, dict):
        return None, "no_data"
    # Identity, not the timestamp: two results can share a timestamp.
    if getattr(coordinator, "diagnostics_published", None) is not data:
        return None, "mismatch"
    if diagnostics.get("generation") != getattr(
        coordinator, "_diagnostics_generation", None
    ):
        return None, "mismatch"
    if diagnostics.get("decision_timestamp") != data.get("decision_timestamp"):
        return None, "mismatch"
    try:
        generated = datetime.fromisoformat(diagnostics["generated_at"])
        age = (now - generated).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None, "no_data"
    if age < 0 or age > DIAGNOSTICS_MAX_AGE_SECONDS:
        return None, "stale"
    return diagnostics, None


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
    diagnostics, diagnostics_reason = _current_diagnostics(coordinator, data, now)
    base = {
        **base,
        "diagnostics": diagnostics,
        "diagnostics_reason": diagnostics_reason,
    }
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
