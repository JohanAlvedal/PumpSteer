"""Independent advisory coordinator for domestic hot water."""

from __future__ import annotations

import asyncio
import copy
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
from .chart import build_diagnostics, build_plan_snapshot
from .const import (
    CONTROL_BLOCK_AND_EXTRA,
    CONTROL_DIRECT,
    MAX_TEMPERATURE_C,
    MIN_TEMPERATURE_C,
    HYGIENE_ENTITY,
    PRODUCTION_ACTIVE_THRESHOLD_W,
    PRODUCTION_CHANGE_DRIVEN,
    PRODUCTION_ENTITY,
    STORAGE_SAVE_INTERVAL,
    STORAGE_VERSION,
    TEMPERATURE_ENTITY,
    UPDATE_INTERVAL,
    control_mode,
)
from .controller import (
    DhwThresholds,
    apply_thermal_confidence_guard,
    classify_dhw_temperature,
)
from .decision import (
    MODE_ADVISORY,
    ExplanationContext,
    apply_direct_control,
    arbitrate,
)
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
_MAX_PRODUCTION_REPORT_AGE_SECONDS = 2 * 3600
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


def _temperature_status(state: Any, now: datetime) -> tuple[float | None, str]:
    """Validate a tank reading and name the first check that rejected it.

    The value is exactly what the validation has always returned; the reason
    code is diagnostic only and never used for a decision.
    """
    if state is None:
        return None, "unavailable"
    if state.attributes.get("restored"):
        return None, "restored"
    if state.state in ("unavailable", "unknown"):
        return None, "unavailable"
    if state.attributes.get("unit_of_measurement") != "°C":
        return None, "invalid_unit"
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None, "invalid_value"
    if not isfinite(value):
        return None, "invalid_value"
    if not MIN_TEMPERATURE_C <= value <= MAX_TEMPERATURE_C:
        return None, "out_of_range"
    timestamps = (
        getattr(state, "last_changed", None),
        getattr(state, "last_updated", None),
        getattr(state, "last_reported", None),
    )
    if any(
        not isinstance(item, datetime) or item.utcoffset() is None
        for item in timestamps
    ):
        return None, "missing_timestamp"
    try:
        changed, updated, reported = (item.timestamp() for item in timestamps)
        age = now.timestamp() - changed
        report_age = now.timestamp() - reported
    except (TypeError, ValueError):
        return None, "invalid_timestamp"
    if not changed <= updated <= reported or age < 0 or report_age < 0:
        return None, "invalid_timestamp"
    if age > _MAX_TEMPERATURE_CHANGE_AGE_SECONDS:
        return None, "stale_changed"
    # Unreachable with the current rules: the order check above requires
    # changed <= reported, so the report is never older than the change.
    # Kept so the reason list mirrors the validation exactly.
    if report_age > _MAX_TEMPERATURE_CHANGE_AGE_SECONDS:
        return None, "stale_reported"
    return value, "ok"


def _temperature(state: Any, now: datetime) -> float | None:
    """Reject restored, invalid, implausible and stale source readings."""
    return _temperature_status(state, now)[0]


def _production_status(
    state: Any, now: datetime | None = None, change_driven: bool = False
) -> tuple[bool | None, str]:
    """Validate the production signal and name the check that rejected it.

    The value is exactly what the validation has always returned; the reason
    code is diagnostic only and never used for a decision.
    """
    if state is None:
        return None, "unavailable"
    if state.attributes.get("restored"):
        return None, "restored"
    now = now or dt_util.utcnow()
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return None, "missing_timestamp"
    age = now.timestamp() - reported.timestamp()
    if age < 0:
        return None, "invalid_timestamp"
    # A change-driven source only reports when its value changes, so the age
    # limit is skipped; the source must turn unavailable on communication loss.
    if not change_driven and age > _MAX_PRODUCTION_REPORT_AGE_SECONDS:
        return None, "stale"
    entity_id = getattr(state, "entity_id", "")
    unit = str(state.attributes.get("unit_of_measurement", "")).strip().lower()
    if state.state in ("on", "off"):
        if unit:
            return None, "invalid_unit"
        if entity_id.startswith("sensor."):
            return None, "invalid_domain"
        return state.state == "on", "ok"
    if state.state in ("unavailable", "unknown"):
        return None, "unavailable"
    if entity_id and not entity_id.startswith("sensor."):
        return None, "invalid_value"
    if unit not in {"w", "kw"}:
        return None, "invalid_unit"
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None, "invalid_value"
    if not isfinite(value):
        return None, "invalid_value"
    return value * (1000 if unit == "kw" else 1) > PRODUCTION_ACTIVE_THRESHOLD_W, "ok"


def _production(state: Any, now: datetime | None = None) -> bool | None:
    """Use only fresh binary states or measured power in W or kW."""
    return _production_status(state, now)[0]


def _hygiene_status_reason(
    state: Any, now: datetime, configured: bool
) -> tuple[str, str]:
    """Return the hygiene status and the check that decided it (diagnostic)."""
    if not configured:
        return "unverified", "not_configured"
    if state is None:
        return "unknown", "unavailable"
    if state.attributes.get("restored"):
        return "unknown", "restored"
    if state.state not in ("on", "off"):
        return "unknown", (
            "unavailable"
            if state.state in ("unavailable", "unknown")
            else "invalid_value"
        )
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return "unknown", "missing_timestamp"
    age = now.timestamp() - reported.timestamp()
    if age < 0:
        return "unknown", "invalid_timestamp"
    if age > _MAX_HYGIENE_REPORT_AGE_SECONDS:
        return "unknown", "stale"
    return ("active" if state.state == "on" else "inactive"), "ok"


def _hygiene_status(state: Any, now: datetime, configured: bool) -> str:
    """Treat an uncertain configured protection signal as a block veto."""
    return _hygiene_status_reason(state, now, configured)[0]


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
        "price_plan_reason": None,
        "price_slots": 0,
        "estimated_saving_percent": None,
        # Learning and margin details: unknown in a fallback, never zero.
        "production_active": None,
        "heating_rate_c_per_hour": None,
        "passive_loss_c_per_hour": None,
        "loss_model": None,
        "passive_hours": None,
        "passive_segment_count": None,
        "heating_segment_count": None,
        "validation_error_c": None,
        "usage_confidence": None,
        "margin_source": None,
        "margin_reason": None,
        "usage_adjusted": None,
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
        # Read once: changing the mode reloads the module.
        self.control_mode = control_mode(self._config())
        # Price-planned extra hot water can engage an immersion heater, so it
        # is only requested when the user chose that mode.
        self.charge.assist_planned = self.control_mode == CONTROL_BLOCK_AND_EXTRA
        self.charge.direct = self.control_mode == CONTROL_DIRECT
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
        # Read-only diagnostics bound to the last published decision.
        self.diagnostics: dict[str, Any] | None = None
        self._diagnostics_generation = 0
        # The published result object ``diagnostics`` explains. Compared by
        # identity, so two results with the same timestamp never mix.
        self.diagnostics_published: dict[str, Any] | None = None
        self._pending_calculation: dict[str, Any] | None = None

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
            # Each model carries its own provenance; the safety store is not
            # always written, so it must not gate learning history.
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
        # HA stop does not unload the entry, so shutdown never saves. Persist
        # the restored (or locked-out) safety state on the first full cycle.
        self._safety_dirty = True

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

    def _finalize(
        self,
        data: dict[str, Any],
        calculation: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Give advisory requests a bounded lifetime and arm their release.

        ``calculation`` holds the intermediate results of the cycle that
        produced ``data``. It is only copied into diagnostics.
        """
        self._cancel_expiry()
        now = dt_util.utcnow()
        discarded = None
        if not self._active:
            data = _fallback("module_stopped")
            discarded = "module_stopped"
        data = self._direct_defaults(data)
        requested, holding = self._lease_needed(data)
        duration = REQUEST_VALIDITY_SECONDS
        if holding and self.safety.hold_since is not None:
            duration = min(
                duration,
                self.safety.hold_since
                + ABSOLUTE_MAX_HOLD_HOURS * 3600
                - now.timestamp(),
            )
            if duration <= 0:
                data = self._direct_defaults(
                    _fallback("absolute_hold_duration_reached")
                )
                requested = False
                discarded = "absolute_hold_duration_reached"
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
        if discarded is not None and calculation:
            # The calculation was replaced here; never show it as the plan.
            calculation = {"discarded_by_finalize": discarded}
        self._record_diagnostics(calculation, result, now)
        # Sensor attribute; taken from the diagnostics of this same result.
        result["decision_stage"] = (
            self.diagnostics.get("decision_stage") if self.diagnostics else None
        )
        return result

    def _direct_defaults(self, data: dict[str, Any]) -> dict[str, Any]:
        """Give every published result its direct-control fail-safe.

        In direct mode anything without an explicit OFF decision, including
        every fallback, expiry and revoke, requests heating, so the water
        heater's own thermostat decides. Block and extra are always off.
        """
        if self.control_mode != CONTROL_DIRECT:
            return data
        result = {**data, "block": False, "extra_hot_water": False}
        result["heating_requested"] = data.get("heating_requested") is not False
        if data.get("status") == "fallback":
            result["explanation"] = (
                "Hot water optimization is paused; the water heater's own "
                "thermostat controls heating."
            )
        return result

    def _lease_needed(self, data: dict[str, Any]) -> tuple[bool, bool]:
        """Return whether the result is a bounded request, and a hold.

        Heat pump modes lease block and extra requests. Direct control leases
        OFF decisions instead, because ON is its safe state.
        """
        if self.control_mode == CONTROL_DIRECT:
            off = data.get("heating_requested") is False
            return off, off and data.get("control_intent") == "hold"
        return bool(data.get("block") or data.get("extra_hot_water")), bool(
            data.get("block")
        )

    def _record_diagnostics(
        self,
        calculation: dict[str, Any] | None,
        published: dict[str, Any],
        now: datetime,
    ) -> None:
        """Replace diagnostics with a copy that belongs to ``published``.

        Every published result passes through here, including fallback,
        revoke and expiry, so older diagnostics can never outlive it.
        """
        self._diagnostics_generation += 1
        self.diagnostics_published = published
        try:
            self.diagnostics = build_diagnostics(
                calculation=calculation,
                published=published,
                generation=self._diagnostics_generation,
                now=now,
                control_mode=MODE_ADVISORY,
                control_strategy=self.control_mode,
            )
        except Exception:
            _LOGGER.debug("Hot water diagnostics failed", exc_info=True)
            self.diagnostics = None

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
            # Handed over before the calculation's first await, so a
            # concurrent update can never receive this cycle's results.
            calculation: dict[str, Any] = {}
            self._pending_calculation = calculation
            try:
                result = await self._calculate()
            finally:
                self._pending_calculation = None
            if generation != self._expiry_generation:
                return self.data or self._finalize(_fallback("decision_withdrawn"))
            return self._finalize(result, calculation)
        except asyncio.CancelledError:
            self.revoke("calculation_cancelled")
            raise
        except Exception:
            self._last_intent = None
            _LOGGER.exception("Hot water update failed open")
            return self._finalize(_fallback("coordinator_error"))

    async def _calculate(
        self, diagnostics: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        # ``trace`` only receives references to results computed below; it is
        # never read by this method and never changes a decision.
        trace: dict[str, Any] = diagnostics if diagnostics is not None else {}
        if diagnostics is None and self._pending_calculation is not None:
            trace = self._pending_calculation
            self._pending_calculation = None
        config = self._config()
        now = dt_util.utcnow()
        now_local = dt_util.as_local(now)
        temperature_entity = config.get(TEMPERATURE_ENTITY)
        temperature_state = (
            self.hass.states.get(temperature_entity) if temperature_entity else None
        )
        temperature, temperature_reason = _temperature_status(temperature_state, now)
        production_entity = config.get(PRODUCTION_ENTITY)
        production_state = (
            self.hass.states.get(production_entity) if production_entity else None
        )
        change_driven = config.get(PRODUCTION_CHANGE_DRIVEN) is True
        producing, production_reason = _production_status(
            production_state, now, change_driven
        )
        hygiene_entity = config.get(HYGIENE_ENTITY)
        hygiene_state = self.hass.states.get(hygiene_entity) if hygiene_entity else None
        hygiene_status, hygiene_reason = _hygiene_status_reason(
            hygiene_state, now, bool(hygiene_entity)
        )
        trace.update(
            now=now,
            thresholds=_THRESHOLDS,
            min_confidence=_MIN_CONFIDENCE,
            temperature=temperature,
            temperature_reason=(
                temperature_reason if temperature_entity else "not_configured"
            ),
            temperature_reported=getattr(temperature_state, "last_reported", None),
            temperature_changed=getattr(temperature_state, "last_changed", None),
            production_configured=bool(production_entity),
            production_reported=getattr(production_state, "last_reported", None),
            production_reporting_mode="change_driven" if change_driven else "periodic",
            producing=producing,
            production_reason=(
                production_reason if production_entity else "not_configured"
            ),
            hygiene_status=hygiene_status,
            hygiene_reason=hygiene_reason,
            hygiene_reported=getattr(hygiene_state, "last_reported", None),
            input_limits={
                "temperature_change_max_age_seconds": (
                    _MAX_TEMPERATURE_CHANGE_AGE_SECONDS
                ),
                "production_report_max_age_seconds": (
                    None if change_driven else _MAX_PRODUCTION_REPORT_AGE_SECONDS
                ),
                "hygiene_report_max_age_seconds": _MAX_HYGIENE_REPORT_AGE_SECONDS,
            },
            request_validity_seconds=REQUEST_VALIDITY_SECONDS,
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
        trace.update(thermal=thermal, thermal_added=thermal_added)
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
        trace.update(usage=usage, usage_added=usage_added, demand=demand)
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
        trace.update(autonomy=autonomy, margin=margin)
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
        trace.update(prices=prices, plan=plan, classification=classified)
        classified = apply_thermal_confidence_guard(
            classified,
            thermal_confidence=thermal.loss_confidence,
            minimum_confidence=_MIN_CONFIDENCE,
        )
        trace.update(guarded_classification=classified)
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
        trace.update(horizon=horizon)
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
        trace.update(shadow=shadow, shadow_veto=self._shadow_veto, vetoed=horizon)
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
        elif (
            producing is True
            and horizon.intent == "hold"
            and self.control_mode != CONTROL_DIRECT
        ):
            # A heat pump cycle in progress is never interrupted. A directly
            # switched heater is meant to be switched off by the plan.
            horizon = replace(horizon, intent="normal", reason="production_active")
        elif now.timestamp() < self._startup_block_until and horizon.intent == "hold":
            horizon = replace(horizon, intent="normal", reason="startup_verification")
        trace.update(guarded=horizon, startup_block_until=self._startup_block_until)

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
        hold_reset = charge.intent != supervised.intent and supervised.intent == "hold"
        if hold_reset:
            self.safety.hold_since = None
            self.safety.hold_counted_since = None
        context = ExplanationContext(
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
        )
        output = arbitrate(
            heating_assist=charge.assist,
            mode=MODE_ADVISORY,
            safety_intent=charge.intent,
            safety_reason=charge.reason,
            warnings=supervised.warnings,
            external_heating_active=False,
            optimization_ready=thermal.loss_confidence >= _MIN_CONFIDENCE,
            context=context,
        )
        if self.control_mode == CONTROL_DIRECT:
            output = apply_direct_control(output, context=context)
        try:
            # Deep copies taken before the storage awaits below, so a
            # concurrent revoke or update cannot change this cycle's state.
            trace.update(
                safety_state=copy.deepcopy(self.safety.as_dict()),
                max_hold_hours=self.safety.max_hold_hours,
                charge_state=copy.deepcopy(self.charge.as_dict()),
                start_delay_minutes=self.charge.start_delay_minutes,
                assist_after_minutes=self.charge.assist_after_minutes,
                assist_planned=self.charge.assist_planned,
            )
        except Exception:
            _LOGGER.debug("Hot water state copy for diagnostics failed", exc_info=True)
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
        trace.update(
            supervised=supervised, charge=charge, hold_reset=hold_reset, output=output
        )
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
            "price_plan_reason": plan.reason,
            "price_slots": len(prices.slots),
            "estimated_saving_percent": shadow.saving_percent if shadow else None,
            "control_intent": output.intent,
            "control_mode": self.control_mode,
            # Direct ON/OFF control only; None in the heat pump modes.
            "heating_requested": output.heating_requested,
            "production_active": producing,
            "hygiene_status": hygiene_status,
            "heat_pump_starts_on_its_own": self.charge.pump_starts_on_its_own,
            # Values this cycle already computed, published for the sensors.
            "heating_rate_c_per_hour": thermal.heating_rate_c_per_hour,
            # The learned passive loss, not the temperature-dependent
            # effective loss behind ``standby_loss_c_per_hour``.
            "passive_loss_c_per_hour": thermal.passive_loss_c_per_hour,
            "loss_model": thermal.loss_model,
            "passive_hours": thermal.passive_hours,
            "passive_segment_count": thermal.passive_segment_count,
            "heating_segment_count": thermal.heating_segment_count,
            "validation_error_c": thermal.validation_error_c,
            # Data coverage (observed days), not verified forecast accuracy.
            "usage_confidence": usage.confidence,
            "margin_source": margin.source,
            "margin_reason": margin.reason,
            "usage_adjusted": margin.usage_adjusted,
        }
