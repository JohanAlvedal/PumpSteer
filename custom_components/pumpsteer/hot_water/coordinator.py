"""Independent advisory coordinator for domestic hot water."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timedelta
from math import isfinite
from typing import Any

from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .autonomy_model import estimate_autonomy
from .capability_model import estimate_safe_margin
from .const import (
    MAX_TEMPERATURE_C,
    MIN_TEMPERATURE_C,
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
from .safety import ChargeController, DhwSafetySupervisor
from .shadow_planner import TankModel, simulate
from .thermal_model import DhwThermalModel
from .usage_model import DhwUsageModel

_LOGGER = logging.getLogger(__name__)
_THRESHOLDS = DhwThresholds(40.0, 45.0, 50.0, 55.0)
_MIN_CONFIDENCE = 50
_MAX_REPORT_AGE_SECONDS = 24 * 3600
_SHADOW_VETO_RELEASE_C = 1.0


def _valid_safety_state(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    for key in ("hold_since", "hold_counted_since", "hold_lockout_until"):
        if key not in value:
            return False
        item = value[key]
        if item is not None and (
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not isfinite(item)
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
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime):
        return None
    try:
        age = now.timestamp() - reported.timestamp()
    except (TypeError, ValueError):
        return None
    if age < 0 or age > _MAX_REPORT_AGE_SECONDS:
        return None
    return value


def _production(state: Any) -> bool | None:
    if state is None:
        return None
    if state.state == "on":
        return True
    if state.state == "off":
        return False
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not isfinite(value):
        return None
    unit = str(state.attributes.get("unit_of_measurement", "")).lower()
    return value * (1000 if unit == "kw" else 1) > 50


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
            logger=_LOGGER,
            name=f"pumpsteer_hot_water_{entry.entry_id}",
            update_interval=UPDATE_INTERVAL,
        )
        self.entry = entry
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
        self._last_intent: str | None = None
        self._shadow_veto = False
        self._startup_block_until = dt_util.utcnow().timestamp() + 10 * 60

    def _config(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    async def async_initialize(self) -> None:
        """Restore isolated learning and safety history before the first update."""
        try:
            thermal = await self._thermal_store.async_load()
            usage = await self._usage_store.async_load()
            safety = await self._safety_store.async_load()
            source = self._config().get(TEMPERATURE_ENTITY)
            source_matches = (
                isinstance(safety, dict) and safety.get("source_entity") == source
            )
            if source_matches:
                self.thermal_model.restore(thermal)
                self.usage_model.restore(usage)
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
        await super().async_shutdown()
        try:
            await self._thermal_store.async_save(self.thermal_model.as_dict())
            await self._usage_store.async_save(self.usage_model.as_dict())
            await self._save_safety()
        except Exception:
            _LOGGER.exception("Hot water state could not be saved on shutdown")

    async def _save_safety(self) -> None:
        await self._safety_store.async_save(
            {
                "source_entity": self._config().get(TEMPERATURE_ENTITY),
                "supervisor": self.safety.as_dict(),
                "charge": self.charge.as_dict(),
            }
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
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._calculate()
        except Exception:
            self._last_intent = None
            _LOGGER.exception("Hot water update failed open")
            return _fallback("coordinator_error")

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
            self.hass.states.get(production_entity) if production_entity else None
        )
        thresholds = _THRESHOLDS
        if not thresholds.valid:
            return _fallback("invalid_threshold_configuration")
        thermal_added = False
        usage_added = False
        if temperature is not None:
            thermal_added = self.thermal_model.add_observation(
                now.timestamp(), temperature, producing
            )
        thermal = self.thermal_model.estimate(temperature, thresholds.comfort_minimum)
        if temperature is not None:
            usage_added = self.usage_model.add_observation(
                timestamp=now.timestamp(),
                temperature=temperature,
                local_datetime=now_local,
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
            now=now_local,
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
            now=now_local,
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
            now_local,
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
        elif prices.current_price is None or not prices.slots:
            horizon = replace(horizon, intent="normal", reason="invalid_price_data")
        elif thermal.loss_confidence < _MIN_CONFIDENCE:
            horizon = replace(
                horizon, intent="normal", reason="insufficient_confidence"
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
                next_charge=plan.next_charge,
                thermal_confidence=thermal.loss_confidence,
                minimum_confidence=_MIN_CONFIDENCE,
            ),
        )
        if (
            self.safety.as_dict() != safety_before
            or self.charge.as_dict() != charge_before
        ):
            await self._save_safety()
        if (thermal_added or usage_added) and (
            self._last_save is None or now - self._last_save >= STORAGE_SAVE_INTERVAL
        ):
            await self._thermal_store.async_save(self.thermal_model.as_dict())
            await self._usage_store.async_save(self.usage_model.as_dict())
            self._last_save = now
        self._last_intent = output.intent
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
            "heat_pump_starts_on_its_own": self.charge.pump_starts_on_its_own,
        }
