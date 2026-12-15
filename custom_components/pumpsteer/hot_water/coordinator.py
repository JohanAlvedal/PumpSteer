"""Independent advisory coordinator for domestic hot water."""

from __future__ import annotations

import asyncio
import logging
from time import monotonic
from dataclasses import replace
from datetime import datetime, timedelta
from math import isfinite
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .autonomy_model import estimate_autonomy
from .capability_model import estimate_safe_margin
from .chart import build_plan_snapshot
from .const import (
    MAX_TEMPERATURE_C,
    MIN_TEMPERATURE_C,
    HYGIENE_ENTITY,
    PRODUCTION_ACTIVE_THRESHOLD_W,
    PRODUCTION_ENTITY,
    STORAGE_SAVE_INTERVAL,
    STORAGE_VERSION,
    TEMPERATURE_ENTITY,
    UPDATE_INTERVAL,
)
from .controller import (
    DhwThresholds,
    apply_thermal_confidence_guard,
    classify_dhw_temperature,
)
from .decision import MODE_ADVISORY, ExplanationContext, arbitrate
from .demand_predictor import DhwDemandPredictor
from .horizon_optimizer import optimize_horizon
from .price_planner import plan_price_window
from .price_source import read_validated_prices
from .safety import ABSOLUTE_MAX_HOLD_HOURS, ChargeController, DhwSafetySupervisor
from .shadow_planner import TankModel, simulate
from .thermal_model import DhwThermalModel
from .usage_model import DhwUsageModel

_LOGGER = logging.getLogger(__name__)
_THRESHOLDS = DhwThresholds(40.0, 45.0, 50.0, 55.0)
_MIN_CONFIDENCE = 50
_MAX_TEMPERATURE_CHANGE_AGE_SECONDS = 2 * 3600
_SHADOW_VETO_RELEASE_C = 1.0
REQUEST_VALIDITY_SECONDS = 90
_MAX_HYGIENE_REPORT_AGE_SECONDS = 2 * 3600
_MAX_CLOCK_DRIFT_SECONDS = 10 * 60


def _valid_safety_state(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    now = dt_util.utcnow().timestamp()
    for key in ("hold_since", "hold_counted_since", "hold_lockout_until"):
        if key not in value:
            return False
        item = value[key]
        if item is not None and (
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not isfinite(item)
            or item < 0
            or item > now + (13 * 3600 if key == "hold_lockout_until" else 60)
        ):
            return False
    for key in ("hold_released_since", "below_comfort_since"):
        item = value.get(key)
        if item is not None and (
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not isfinite(item)
            or not 0 <= item <= now + 60
        ):
            return False
    temperature = value.get("below_comfort_min_temperature")
    if temperature is not None and (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not isfinite(temperature)
        or not MIN_TEMPERATURE_C <= temperature <= MAX_TEMPERATURE_C
    ):
        return False
    if value.get("force_latched") not in (True, False, None):
        return False
    if value["hold_since"] is None and (
        value["hold_counted_since"] is not None
        or value.get("hold_released_since") is not None
    ):
        return False
    return True


def _temperature(state: Any, now: datetime) -> float | None:
    """Reject restored, invalid, implausible and stale source readings."""
    if state is None or state.attributes.get("restored"):
        return None
    if state.attributes.get("unit_of_measurement") != "°C":
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not isfinite(value) or not MIN_TEMPERATURE_C <= value <= MAX_TEMPERATURE_C:
        return None
    timestamps = (
        getattr(state, "last_changed", None),
        getattr(state, "last_updated", None),
        getattr(state, "last_reported", None),
    )
    if any(
        not isinstance(item, datetime) or item.utcoffset() is None
        for item in timestamps
    ):
        return None
    try:
        changed, updated, reported = (item.timestamp() for item in timestamps)
        age = now.timestamp() - changed
        report_age = now.timestamp() - reported
    except (TypeError, ValueError):
        return None
    if (
        not changed <= updated <= reported
        or age < 0
        or age > _MAX_TEMPERATURE_CHANGE_AGE_SECONDS
        or report_age < 0
        or report_age > _MAX_TEMPERATURE_CHANGE_AGE_SECONDS
    ):
        return None
    return value


def _production(state: Any, now: datetime | None = None) -> bool | None:
    """Use only fresh binary states or measured power in W or kW."""
    if state is None or state.attributes.get("restored"):
        return None
    now = now or dt_util.utcnow()
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return None
    age = now.timestamp() - reported.timestamp()
    if age < 0 or age > 2 * 3600:
        return None
    entity_id = getattr(state, "entity_id", "")
    unit = str(state.attributes.get("unit_of_measurement", "")).strip().lower()
    if state.state == "on":
        return True if not unit and not entity_id.startswith("sensor.") else None
    if state.state == "off":
        return False if not unit and not entity_id.startswith("sensor.") else None
    if entity_id and not entity_id.startswith("sensor."):
        return None
    if unit not in {"w", "kw"}:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not isfinite(value):
        return None
    return value * (1000 if unit == "kw" else 1) > PRODUCTION_ACTIVE_THRESHOLD_W


def _hygiene_status(state: Any, now: datetime, configured: bool) -> str:
    """Treat an uncertain configured protection signal as a block veto."""
    if not configured:
        return "unverified"
    if state is None or state.attributes.get("restored"):
        return "unknown"
    if state.state not in ("on", "off"):
        return "unknown"
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return "unknown"
    age = now.timestamp() - reported.timestamp()
    if age < 0 or age > _MAX_HYGIENE_REPORT_AGE_SECONDS:
        return "unknown"
    return "active" if state.state == "on" else "inactive"


def _fallback(reason: str) -> dict[str, Any]:
    return {
        "block": False,
        "extra_hot_water": False,
        "safety_problem": True,
        "status": "fallback",
        "reason": reason,
        "explanation": "Hot water optimization is paused; normal production is allowed.",
        "warnings": [reason],
        "temperature": None,
        "next_charge": None,
        "remaining_minutes": None,
        "confidence": 0,
        "learning_status": "unavailable",
        "price_plan_status": "unavailable",
        "price_reason": reason,
        "price_slots": 0,
        "estimated_saving_percent": None,
    }


class HotWaterCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Run WaterSteer's models without a physical actuator or PI dependency."""

    def __init__(self, hass: Any, entry: Any) -> None:
        super().__init__(
            hass,
            config_entry=entry,
            logger=_LOGGER,
            name=f"pumpsteer_hot_water_{entry.entry_id}",
            update_interval=UPDATE_INTERVAL,
        )
        self.entry = entry
        self._source_entity = self._config().get(TEMPERATURE_ENTITY)
        self.thermal_model = DhwThermalModel()
        self.usage_model = DhwUsageModel()
        self.demand_predictor = DhwDemandPredictor(enable_ml=False)
        self.safety = DhwSafetySupervisor()
        self.charge = ChargeController()
        # Price-planned extra hot water can engage an immersion heater.
        self.charge.assist_planned = False
        self._thermal_store = Store(
            hass, STORAGE_VERSION, f"pumpsteer.{entry.entry_id}.dhw_thermal"
        )
        self._usage_store = Store(
            hass, STORAGE_VERSION, f"pumpsteer.{entry.entry_id}.dhw_usage"
        )
        self._safety_store = Store(
            hass, STORAGE_VERSION, f"pumpsteer.{entry.entry_id}.dhw_safety"
        )
        self._last_save: datetime | None = None
        self._safety_dirty = False
        self._last_intent: str | None = None
        self._shadow_veto = False
        self._startup_block_until = dt_util.utcnow().timestamp() + 10 * 60
        self._active = True
        self._expiry_handle: asyncio.TimerHandle | None = None
        self._expiry_generation = 0
        self._hygiene_unsub: Any = None
        self._last_wall_time: float | None = None
        self._last_monotonic_time: float | None = None
        # Read-only copy of the latest calculation for the panel charts.
        self.chart_snapshot: dict[str, Any] | None = None

    def _config(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    async def async_initialize(self) -> None:
        """Restore isolated learning and safety history before the first update."""
        try:
            thermal = await self._thermal_store.async_load()
            usage = await self._usage_store.async_load()
            safety = await self._safety_store.async_load()
            source = self._source_entity
            source_matches = (
                isinstance(safety, dict) and safety.get("source_entity") == source
            )
            if source_matches:
                now = dt_util.utcnow().timestamp()
                for model, payload in (
                    (self.thermal_model, thermal),
                    (self.usage_model, usage),
                ):
                    if (
                        source
                        and isinstance(payload, dict)
                        and payload.get("source_entity") == source
                    ):
                        model.restore(payload, now=now)
            if source_matches and _valid_safety_state(safety.get("supervisor")):
                self.safety.restore(safety["supervisor"])
                self.charge.restore(safety.get("charge"))
                # Restore learning, but never resume an old active charge.
                self.charge._reset()
                if self.safety.hold_since is not None:
                    self.safety.hold_since = None
                    self.safety.hold_counted_since = None
                    restart_lockout = dt_util.utcnow().timestamp() + 3600
                    self.safety.hold_lockout_until = max(
                        self.safety.hold_lockout_until or 0, restart_lockout
                    )
            elif thermal is not None or usage is not None or safety is not None:
                self.safety.hold_lockout_until = (
                    dt_util.utcnow().timestamp() + 12 * 3600
                )
        except Exception:
            _LOGGER.exception("Hot water state could not be restored")
            self.safety.hold_lockout_until = dt_util.utcnow().timestamp() + 12 * 3600

    async def async_shutdown(self) -> None:
        """Stop polling and persist the module's own model state."""
        self.revoke("module_unloading", stop=True)
        if self._hygiene_unsub is not None:
            self._hygiene_unsub()
            self._hygiene_unsub = None
        await super().async_shutdown()
        try:
            await self._save_safety()
            await self._save_models()
        except Exception:
            _LOGGER.exception("Hot water state could not be saved on shutdown")

    async def _save_models(self) -> None:
        for store, model in (
            (self._thermal_store, self.thermal_model),
            (self._usage_store, self.usage_model),
        ):
            await store.async_save(
                {**model.as_dict(), "source_entity": self._source_entity}
            )

    async def _save_safety(self) -> None:
        self._safety_dirty = True
        await self._safety_store.async_save(
            {
                "source_entity": self._source_entity,
                "supervisor": self.safety.as_dict(),
                "charge": self.charge.as_dict(),
            }
        )
        self._safety_dirty = False

    def _cancel_expiry(self) -> None:
        self._expiry_generation += 1
        if self._expiry_handle is not None:
            self._expiry_handle.cancel()
            self._expiry_handle = None

    def _finalize(self, data: dict[str, Any]) -> dict[str, Any]:
        """Give advisory requests a bounded lifetime and arm their release."""
        self._cancel_expiry()
        now = dt_util.utcnow()
        if not self._active:
            data = _fallback("module_stopped")
        requested = bool(data.get("block") or data.get("extra_hot_water"))
        duration = REQUEST_VALIDITY_SECONDS
        if data.get("block") and self.safety.hold_since is not None:
            duration = min(
                duration,
                self.safety.hold_since
                + ABSOLUTE_MAX_HOLD_HOURS * 3600
                - now.timestamp(),
            )
            if duration <= 0:
                data = _fallback("absolute_hold_duration_reached")
                requested = False
        result = {
            **data,
            "decision_timestamp": now.isoformat(),
            "valid_until": (
                (now + timedelta(seconds=duration)).isoformat() if requested else None
            ),
        }
        if requested:
            generation = self._expiry_generation
            self._expiry_handle = asyncio.get_running_loop().call_later(
                duration,
                self._expire_request,
                generation,
            )
        return result

    def _expire_request(self, generation: int) -> None:
        """Publish an off transition even when no new calculation arrives."""
        if generation != self._expiry_generation or not self._active:
            return
        self._last_intent = None
        self.async_set_updated_data(self._finalize(_fallback("decision_expired")))

    def revoke(self, reason: str, *, stop: bool = False) -> None:
        """Withdraw requests before a module shutdown or entry reload."""
        if stop:
            self._active = False
        self._last_intent = None
        self.async_set_updated_data(self._finalize(_fallback(reason)))

    def start_hygiene_listener(self) -> None:
        """Withdraw an active request as soon as the protection signal changes."""
        source = self._config().get(HYGIENE_ENTITY)
        if not source or self._hygiene_unsub is not None:
            return

        @callback
        def changed(event: Any) -> None:
            status = _hygiene_status(
                event.data.get("new_state"), dt_util.utcnow(), True
            )
            if status != "inactive":
                self.revoke(
                    "hygiene_program_active"
                    if status == "active"
                    else "hygiene_signal_unavailable"
                )

        self._hygiene_unsub = async_track_state_change_event(
            self.hass, [source], changed
        )

    def _shadow(
        self,
        now: datetime,
        temperature: float | None,
        thermal: Any,
        thresholds: DhwThresholds,
        slots: tuple,
        demand: Any,
        intent: str,
        plan: Any,
    ) -> Any:
        if (
            temperature is None
            or thermal.heating_rate_c_per_hour is None
            or thermal.standby_loss_c_per_hour is None
            or not slots
        ):
            return None
        coefficient = thermal.loss_coefficient_per_hour
        ambient = thermal.ambient_estimate_c
        fixed_loss = thermal.passive_loss_c_per_hour or thermal.standby_loss_c_per_hour

        def loss(value: float) -> float:
            if coefficient is not None and ambient is not None:
                return max(0.0, coefficient * (value - ambient))
            return fixed_loss

        return simulate(
            now=now,
            temperature=temperature,
            tank=TankModel(
                loss_c_per_hour=loss,
                heating_rate_c_per_hour=thermal.heating_rate_c_per_hour,
                comfort_minimum=thresholds.comfort_minimum,
                start_below=(thresholds.comfort_minimum + thresholds.normal_target) / 2,
                stop_at=thresholds.normal_target,
                start_delay_hours=self.charge.start_delay_minutes / 60,
            ),
            price_slots=slots,
            demand=demand.buckets,
            hold_until=(
                plan.next_charge or now + timedelta(hours=self.safety.max_hold_hours)
                if intent == "hold"
                else None
            ),
            window_start=plan.next_charge,
            window_end=plan.charge_end,
            window_target=plan.planned_target,
            trace=True,
        )

    def _record_chart_snapshot(self, **kwargs: Any) -> None:
        """Keep an observational copy for charts; never affect a decision."""
        try:
            output = kwargs["output"]
            hold_until = None
            if output.block:
                # Same hold horizon that the shadow simulation assumes.
                hold_until = kwargs["plan"].next_charge or kwargs["now"] + timedelta(
                    hours=self.safety.max_hold_hours
                )
            config = kwargs.pop("config")
            price_entity = config.get("electricity_price_entity")
            price_state = self.hass.states.get(price_entity) if price_entity else None
            self.chart_snapshot = build_plan_snapshot(
                **kwargs,
                min_confidence=_MIN_CONFIDENCE,
                hold_until=hold_until,
                price_unit=(
                    price_state.attributes.get("unit_of_measurement")
                    if price_state is not None
                    else None
                ),
            )
        except Exception:
            _LOGGER.debug("Hot water chart snapshot failed", exc_info=True)
            self.chart_snapshot = None

    async def _async_update_data(self) -> dict[str, Any]:
        if not self._active:
            return self._finalize(_fallback("module_stopped"))
        wall_time = dt_util.utcnow().timestamp()
        monotonic_time = monotonic()
        if self._last_wall_time is not None and self._last_monotonic_time is not None:
            wall_elapsed = wall_time - self._last_wall_time
            monotonic_elapsed = monotonic_time - self._last_monotonic_time
            if abs(wall_elapsed - monotonic_elapsed) > _MAX_CLOCK_DRIFT_SECONDS:
                self.safety.hold_lockout_until = wall_time + 12 * 3600
                self._last_wall_time = wall_time
                self._last_monotonic_time = monotonic_time
                self.revoke("system_clock_changed")
                try:
                    await self._save_safety()
                except Exception:
                    _LOGGER.exception("Hot water clock lockout could not be saved")
                return self._finalize(_fallback("system_clock_changed"))
        self._last_wall_time = wall_time
        self._last_monotonic_time = monotonic_time
        try:
            generation = self._expiry_generation
            result = await self._calculate()
            if generation != self._expiry_generation:
                return self.data or self._finalize(_fallback("decision_withdrawn"))
            return self._finalize(result)
        except asyncio.CancelledError:
            self.revoke("calculation_cancelled")
            raise
        except Exception:
            self._last_intent = None
            _LOGGER.exception("Hot water update failed open")
            return self._finalize(_fallback("coordinator_error"))

    async def _calculate(self) -> dict[str, Any]:
        config = self._config()
        now = dt_util.utcnow()
        now_local = dt_util.as_local(now)
        temperature_entity = config.get(TEMPERATURE_ENTITY)
        temperature_state = (
            self.hass.states.get(temperature_entity) if temperature_entity else None
        )
        temperature = _temperature(temperature_state, now)
        production_entity = config.get(PRODUCTION_ENTITY)
        producing = _production(
            self.hass.states.get(production_entity) if production_entity else None,
            now,
        )
        hygiene_entity = config.get(HYGIENE_ENTITY)
        hygiene_status = _hygiene_status(
            self.hass.states.get(hygiene_entity) if hygiene_entity else None,
            now,
            bool(hygiene_entity),
        )
        thresholds = _THRESHOLDS
        if not thresholds.valid:
            return _fallback("invalid_threshold_configuration")
        thermal_added = False
        usage_added = False
        if temperature is not None:
            report_time = temperature_state.last_reported
            sample_timestamp = report_time.timestamp()
            sample_local = dt_util.as_local(report_time)
            thermal_added = self.thermal_model.add_observation(
                sample_timestamp, temperature, producing
            )
        thermal = self.thermal_model.estimate(temperature, thresholds.comfort_minimum)
        if temperature is not None:
            usage_added = self.usage_model.add_observation(
                timestamp=sample_timestamp,
                temperature=temperature,
                local_datetime=sample_local,
                heating_active=producing,
                standby_loss_c_per_hour=thermal.standby_loss_c_per_hour,
            )
        usage = self.usage_model.estimate(now_local=now_local, occupancy=None)
        demand = self.demand_predictor.predict(
            usage_model=self.usage_model,
            now_local=now_local,
            occupancy=None,
            statistical_confidence=usage.confidence,
            hours=24,
        )
        autonomy = estimate_autonomy(
            current_temperature=temperature,
            comfort_minimum=thresholds.comfort_minimum,
            standby_loss_c_per_hour=thermal.standby_loss_c_per_hour,
            thermal_confidence=thermal.loss_confidence,
            usage_confidence=usage.confidence,
            usage_forecast=usage.forecast,
        )
        margin = estimate_safe_margin(
            passive_autonomy_minutes=autonomy.passive_minutes,
            predicted_autonomy_minutes=autonomy.predicted_minutes,
            thermal_confidence=thermal.loss_confidence,
            usage_confidence=usage.confidence,
        )
        prices = read_validated_prices(self.hass, config, now_local)
        plan = plan_price_window(
            now=now,
            current_temperature=temperature,
            comfort_minimum=thresholds.comfort_minimum,
            normal_target=thresholds.normal_target,
            precharge_target=thresholds.precharge_target,
            predicted_autonomy_minutes=margin.minutes,
            autonomy_confidence=margin.confidence,
            heating_rate_c_per_hour=thermal.heating_rate_c_per_hour,
            current_price=prices.current_price,
            price_slots=prices.slots,
            minimum_confidence=_MIN_CONFIDENCE,
            start_delay_minutes=self.charge.start_delay_minutes,
        )
        classified = classify_dhw_temperature(temperature, thresholds)
        classified = apply_thermal_confidence_guard(
            classified,
            thermal_confidence=thermal.loss_confidence,
            minimum_confidence=_MIN_CONFIDENCE,
        )
        horizon = optimize_horizon(
            now=now,
            current_temperature=temperature,
            comfort_minimum=thresholds.comfort_minimum,
            normal_target=thresholds.normal_target,
            precharge_target=thresholds.precharge_target,
            safe_margin_minutes=margin.minutes,
            safe_margin_confidence=margin.confidence,
            demand=demand,
            occupancy=None,
            price_plan=plan,
            price_input_valid=prices.current_price is not None,
            safety_allowed=classified.allowed,
            safety_request=classified.request,
            safety_force_request=classified.force_request or self.safety.force_latched,
            optimization_allowed=True,
            holding=self._last_intent == "hold",
        )
        shadow = self._shadow(
            now,
            temperature,
            thermal,
            thresholds,
            prices.slots,
            demand,
            horizon.intent,
            plan,
        )
        veto_limit = thresholds.comfort_minimum + (
            _SHADOW_VETO_RELEASE_C if self._shadow_veto else 0.0
        )
        self._shadow_veto = (
            horizon.intent == "hold"
            and shadow is not None
            and shadow.optimized.min_temperature < veto_limit
        ) or (self._shadow_veto and horizon.intent == "hold" and shadow is None)
        if self._shadow_veto:
            horizon = replace(
                horizon,
                intent="normal",
                reason="shadow_simulation_predicts_comfort_breach",
            )
        if temperature is None:
            horizon = replace(horizon, intent="normal", reason="invalid_temperature")
        elif hygiene_status == "active":
            horizon = replace(horizon, intent="normal", reason="hygiene_program_active")
        elif hygiene_status == "unknown":
            horizon = replace(
                horizon, intent="normal", reason="hygiene_signal_unavailable"
            )
        elif prices.current_price is None or not prices.slots:
            horizon = replace(horizon, intent="normal", reason="invalid_price_data")
        elif thermal.loss_confidence < _MIN_CONFIDENCE:
            horizon = replace(
                horizon, intent="normal", reason="insufficient_confidence"
            )
        elif production_entity and producing is None:
            horizon = replace(
                horizon, intent="normal", reason="production_signal_unavailable"
            )
        elif producing is True and horizon.intent == "hold":
            horizon = replace(horizon, intent="normal", reason="production_active")
        elif now.timestamp() < self._startup_block_until and horizon.intent == "hold":
            horizon = replace(horizon, intent="normal", reason="startup_verification")

        safety_before = self.safety.as_dict()
        charge_before = self.charge.as_dict()
        supervised = self.safety.evaluate(
            now=now.timestamp(),
            temperature=temperature,
            absolute_minimum=thresholds.absolute_minimum,
            comfort_minimum=thresholds.comfort_minimum,
            proposed_intent=horizon.intent,
            proposed_reason=horizon.reason,
            warnings=(
                ("invalid_price_data",)
                if prices.current_price is None or not prices.slots
                else ()
            ),
            normal_target=thresholds.normal_target,
        )
        charge = self.charge.evaluate(
            now=now.timestamp(),
            intent=supervised.intent,
            reason=supervised.reason,
            temperature=temperature,
            producing=producing,
            target_for={
                "heat": (
                    thresholds.comfort_minimum + 1.0
                    if supervised.reason == "comfort_recovery_requires_heat"
                    else (thresholds.normal_target + thresholds.precharge_target) / 2
                ),
                "precharge": thresholds.precharge_target,
            },
        )
        if charge.intent != supervised.intent and supervised.intent == "hold":
            self.safety.hold_since = None
            self.safety.hold_counted_since = None
        output = arbitrate(
            heating_assist=charge.assist,
            mode=MODE_ADVISORY,
            safety_intent=charge.intent,
            safety_reason=charge.reason,
            warnings=supervised.warnings,
            external_heating_active=False,
            optimization_ready=thermal.loss_confidence >= _MIN_CONFIDENCE,
            context=ExplanationContext(
                temperature=temperature,
                absolute_minimum=thresholds.absolute_minimum,
                comfort_minimum=thresholds.comfort_minimum,
                normal_target=thresholds.normal_target,
                hold_minutes=supervised.hold_minutes,
                max_hold_hours=self.safety.max_hold_hours,
                next_charge=(
                    plan.next_charge.astimezone(now_local.tzinfo)
                    if plan.next_charge
                    else None
                ),
                thermal_confidence=thermal.loss_confidence,
                minimum_confidence=_MIN_CONFIDENCE,
            ),
        )
        if (
            self._safety_dirty
            or self.safety.as_dict() != safety_before
            or self.charge.as_dict() != charge_before
        ):
            await self._save_safety()
        if (thermal_added or usage_added) and (
            self._last_save is None or now - self._last_save >= STORAGE_SAVE_INTERVAL
        ):
            await self._save_models()
            self._last_save = now
        self._last_intent = output.intent
        self._record_chart_snapshot(
            now=now,
            thresholds=thresholds,
            temperature=temperature,
            confidence=thermal.loss_confidence,
            prices=prices,
            plan=plan,
            shadow=shadow,
            output=output,
            config=config,
        )
        return {
            "block": output.block,
            "extra_hot_water": output.extra_hot_water,
            "safety_problem": bool(output.warnings) or temperature is None,
            "status": output.status,
            "reason": output.reason,
            "explanation": output.explanation,
            "warnings": list(output.warnings),
            "temperature": temperature,
            "next_charge": plan.next_charge,
            "remaining_minutes": margin.minutes,
            "confidence": thermal.loss_confidence,
            "learning_status": "ready"
            if thermal.loss_confidence >= _MIN_CONFIDENCE
            else "learning",
            "price_plan_status": plan.status,
            "price_reason": prices.reason,
            "price_slots": len(prices.slots),
            "estimated_saving_percent": shadow.saving_percent if shadow else None,
            "control_intent": output.intent,
            "production_active": producing,
            "hygiene_status": hygiene_status,
            "heat_pump_starts_on_its_own": self.charge.pump_starts_on_its_own,
        }
