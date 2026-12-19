import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import homeassistant.util.dt as dt_util
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import StateType

from .thermal_model import ThermalModel

from .const import SAVINGS_KWH_OPTION
from .control import PIController
from .indoor_temperature import read_indoor_temperature
from .electricity_price import (
    PRICE_EXPENSIVE,
    PRICE_NORMAL,
    async_get_price_thresholds,
    classify_price_list,
    filter_short_peaks,
)
from .holiday import async_update_holiday
from .ohmigo import async_push_ohmigo
from .outdoor_temperature import (
    OUTDOOR_BACKUP_KEY,
    OUTDOOR_MODE_SENSOR,
    OUTDOOR_PRIMARY_KEY,
    WEATHER_ENTITY_KEY,
    combine_outdoor_temperature,
    outdoor_mode,
    outdoor_weights,
    read_backup_temperature,
    read_outdoor_temperature,
    read_pair_temperature,
    read_weather_temperature,
)
from .pump_log import log_event, log_mode_change
from .savings import (
    DEFAULT_KWH_PER_C_HOUR,
    SavingsSample,
    price_scale_to_currency,
    savings_signal,
)
from .settings import (
    BRAKE_DELTA_C,
    BRAKE_HOLD_MINUTES,
    COMFORT_FLOOR_BY_AGGRESSIVENESS,
    DEFAULT_AGGRESSIVENESS,
    DEFAULT_HOUSE_INERTIA,
    DEFAULT_SUMMER_THRESHOLD,
    DEFAULT_TARGET_TEMP,
    HOLIDAY_TEMP,
    MAX_FAKE_TEMP,
    MIN_FAKE_TEMP,
    PEAK_FILTER_MIN_DURATION_MINUTES,
    PID_INTEGRAL_CLAMP,
    PID_KD,
    PID_KI,
    PID_KP,
    PID_OUTPUT_CLAMP,
    PRECOOL_LOOKAHEAD,
    PRECOOL_MARGIN,
    PREHEAT_BOOST_C,
    PREHEAT_HEADROOM_BY_AGGRESSIVENESS,
    PREHEAT_ON_MISSING_FORECAST,
    PRICE_LOOKAHEAD_HOURS,
    RAMP_OUT_FACTOR,
    RAMP_MAX_MINUTES,
    RAMP_MIN_MINUTES,
    RAMP_SCALE,
    STARTUP_REPORT_GRACE_MINUTES,
    STARTUP_RETRY_SECONDS,
    TEMPERATURE_UPDATE_TOLERANCE_C,
)
from .utils import (
    compute_price_slot_index,
    detect_price_interval_minutes,
    get_attr,
    get_state,
    get_temperature,
    get_version,
    safe_float,
)

_LOGGER = logging.getLogger(__name__)

DOMAIN = "pumpsteer"
SW_VERSION = get_version()

# Operating modes.
MODE_SUMMER = "summer_mode"
MODE_PRECOOL = "precool"
MODE_PREHEAT = "preheating"
MODE_PREBRAKE = "pre_braking"
MODE_BRAKING = "braking"
MODE_BRAKE_HOLD = "brake_hold"
MODE_PI = "normal"
MODE_HOLIDAY = "holiday"
MODE_ERROR = "error"
MODE_SAFE = "safe_mode"


class _TemperatureValidation(Enum):
    VALID = "valid"
    UPDATED = "updated"
    INVALID = "invalid"


_RESTORE_BRAKE_RAMP = "brake_ramp"
_RESTORE_BRAKE_LAST_T = "brake_last_t"
_RESTORE_BRAKE_LAST_EXPENSIVE_T = "brake_last_expensive_t"
_RESTORE_WAS_BRAKING = "was_braking_last_cycle"
_RESTORE_LAST_CONTROL_T = "last_control_t"

# Safe mode keeps controller memory (PI integral, brake/preheat ramps) through
# short outages: a brief sensor dropout, a restart, or the price-list rollover
# at midnight. After a longer outage the controller starts clean, as before.
# Output during safe mode is unchanged (real outdoor passthrough or nothing).
_SAFE_MODE_STATE_HOLD_SECONDS: float = 1800.0

# Maximum dt_seconds allowed in _update_brake_ramp.
# Caps the step size so a long gap between mode transitions (e.g. normal →
# braking at a slot boundary, or braking → normal when price is reclassified)
# does not cause a large jump in brake_ramp in a single cycle.
# 60 s = one polling cycle → max ±5% per step at ramp_in/out = 20 min.
_BRAKE_RAMP_MAX_DT_SECONDS: float = 60.0

# Allow ordinary scheduling gaps and 30–120 s polling, while preventing a
# long outage from being counted as continuous preheating in one update.
_PREHEAT_RAMP_MAX_DT_SECONDS: float = 300.0


class PumpSteerSensor(RestoreEntity):
    """
    PumpSteer heat pump controller.

    State machine:
        safe_mode    -> required temperature/price input missing or invalid
        summer_mode  -> outdoor >= summer_threshold, passthrough
        precool      -> forecast shows warm period coming, raise fake temp
        preheating   -> expensive period coming, bounded forecast-driven boost
        pre_braking  -> expensive period imminent, price-only brake ramp
        braking      -> expensive period active, PI integral frozen
        brake_hold   -> short gap before another expensive period, factor held
        holiday      -> lower target, otherwise same PI/price logic
        normal       -> PI regulates fake temp toward target
    """

    _attr_has_entity_name = True
    _attr_translation_key = "control_temperature"
    # Keep display-only forecasts and summaries out of Recorder.
    _unrecorded_attributes = frozenset({"price_plan", "thermal_shadow"})

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry):
        self.hass = hass
        self._last_entry_options = dict(config_entry.options)
        self._config_entry = config_entry
        self._state: Optional[float] = None
        self._attributes: Dict[str, Any] = {}
        # Only live, qualified inputs; never populated from restored attributes.
        self._input_temperatures: Dict[str, Optional[float]] = {}
        self._input_temperature_attributes: Dict[str, Optional[Dict[str, Any]]] = {}
        self._outdoor_active_entity: Optional[str] = None
        self._outdoor_primary_entity: Optional[str] = None
        self._outdoor_primary_recovery: int = 0
        # Own sensor selected by the primary/backup pair (equals the active
        # entity in sensor mode) and weather-source state for other modes.
        self._outdoor_selected_sensor: Optional[str] = None
        self._outdoor_source_identity: Optional[tuple] = None
        self._outdoor_weather_active: Optional[bool] = None
        self._outdoor_weather_recovery: int = 0
        self._indoor_source_identity: Optional[tuple] = None
        self._input_temperature_signal = (
            f"{DOMAIN}_{config_entry.entry_id}_input_temperatures"
        )
        self._ohmigo_last_push = None
        self._temperature_reported_after: Optional[datetime] = None
        self._remove_start_listener = None
        self._remove_start_retry = None
        self._temperature_unloaded = False
        self._update_in_progress = False
        self._options_update_pending = False

        self._pi = PIController()
        self._pi_precool_paused: bool = False
        self._thermal_model = ThermalModel()
        # Thermal Learning is observational and cannot change control output.
        self._thermal_learning_active: bool = False
        self._thermal_learning_reason: str = "not_evaluated"
        from .forecast import WeatherCache

        self._weather_cache = WeatherCache()
        self._weather_source = self._cfg().get("weather_entity")
        self._last_outlook: Optional[Any] = None
        self._last_pi_result = None

        self._brake_ramp: float = 0.0
        self._preheat_ramp: float = 0.0
        self._preheat_last_t: Optional[datetime] = None
        self._brake_last_t: Optional[datetime] = None
        self._brake_last_expensive_t: Optional[datetime] = None

        # Track whether the previous control cycle had active braking.
        # Used to trigger a thermal-model fit only when a brake phase has ended.
        self._was_braking_last_cycle: bool = False
        # Time of the last cycle that produced a regular (non-safe) output.
        self._last_control_t: Optional[datetime] = None
        # True while controller memory is kept across an outage (or restored).
        self._controller_held: bool = False
        self._ramp_in_minutes: float = 15.0
        self._ramp_out_minutes: float = 15.0

        self._last_price_categories: List[str] = []
        self._p30: float = 0.0
        self._p80: float = 0.0
        self._current_price: Optional[float] = None
        self._current_price_unit: Optional[str] = None
        # Display/estimation only; never read by control decisions.
        self._price_reference: Optional[float] = None
        self._price_plan: List[Dict[str, Any]] = []

        # Cache price thresholds once per calendar day per entity.
        # Recomputing every hour caused mid-slot reclassification: P80 could
        # shift just enough to flip an ongoing expensive slot to normal,
        # releasing the brake unexpectedly. Caching per day means thresholds
        # are stable throughout the day and only refresh when new price data
        # arrives at midnight.
        self._price_thresholds_cached_date: Optional[str] = None  # "YYYY-MM-DD"
        self._price_thresholds_entity_id: Optional[str] = None
        self._cached_p30: float = 0.0
        self._cached_p80: float = 0.0

        # Track previous aggressiveness to detect transition into aggressiveness=0.
        # The PI reset should happen once on entry, not on every cycle.
        self._prev_aggressiveness: Optional[int] = None
        self._prev_mode: Optional[str] = None
        self._bridge_short_dip_active: bool = False

        # Store the remove callback returned by add_update_listener so it can
        # be cleaned up on unload.
        self._remove_update_listener = None

        self._attr_unique_id = config_entry.entry_id
        # Keep the legacy default ID used by notifications before registration.
        # HA still resolves existing (including user-renamed) entities by unique_id.
        self.entity_id = "sensor.pumpsteer"
        self._forecast_available_last: Optional[bool] = None
        self._safe_mode_warned: bool = False
        self._helper_fallback_issues: Dict[str, Optional[str]] = {
            "target_temperature": None,
            "summer_threshold": None,
            "aggressiveness": None,
            "house_inertia": None,
        }
        self._price_issue: Optional[str] = None
        self._attr_unit_of_measurement = "°C"
        self._attr_device_class = "temperature"
        self._attr_state_class = "measurement"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            name="PumpSteer",
            manufacturer="PumpSteer",
            model="Heat Pump Controller",
            sw_version=SW_VERSION,
        )

    @property
    def unique_id(self) -> str:
        return self._attr_unique_id

    @property
    def state(self) -> StateType:
        return self._state

    @property
    def extra_state_attributes(self) -> dict:
        return self._attributes

    @property
    def unit_of_measurement(self) -> str:
        return self._attr_unit_of_measurement

    @property
    def device_class(self) -> str:
        return self._attr_device_class

    @property
    def icon(self) -> str:
        return "mdi:thermostat-box"

    @property
    def available(self) -> bool:
        return self._state is not None

    @property
    def should_poll(self) -> bool:
        return True

    @property
    def extra_restore_state_data(self):
        """Persist control memory and bounded diagnostic summaries."""
        from homeassistant.helpers.restore_state import ExtraStoredData

        try:
            shadow = self._thermal_model.shadow_state()
        except Exception:
            _LOGGER.exception("Could not save thermal shadow diagnostics")
            shadow = None

        pi_integral = self._pi.integral
        preheat_ramp = self._preheat_ramp
        previous_aggressiveness = self._prev_aggressiveness

        class _ControlData(ExtraStoredData):
            def __init__(
                self,
                brake_ramp,
                brake_last_t,
                brake_last_expensive_t,
                was_braking,
                last_control_t,
            ):
                self.brake_ramp = brake_ramp
                self.brake_last_t = brake_last_t
                self.brake_last_expensive_t = brake_last_expensive_t
                self.was_braking = was_braking
                self.last_control_t = last_control_t

            def as_dict(self):
                return {
                    "thermal_shadow": shadow,
                    "pi_integral": pi_integral,
                    "preheat_ramp": preheat_ramp,
                    "previous_aggressiveness": previous_aggressiveness,
                    _RESTORE_WAS_BRAKING: self.was_braking,
                    _RESTORE_BRAKE_RAMP: self.brake_ramp,
                    _RESTORE_BRAKE_LAST_T: (
                        self.brake_last_t.isoformat() if self.brake_last_t else None
                    ),
                    _RESTORE_BRAKE_LAST_EXPENSIVE_T: (
                        self.brake_last_expensive_t.isoformat()
                        if self.brake_last_expensive_t
                        else None
                    ),
                    _RESTORE_LAST_CONTROL_T: (
                        self.last_control_t.isoformat() if self.last_control_t else None
                    ),
                }

        return _ControlData(
            self._brake_ramp,
            self._brake_last_t,
            self._brake_last_expensive_t,
            self._was_braking_last_cycle,
            self._last_control_t,
        )

    async def async_added_to_hass(self) -> None:
        # On reload while HA is running, source entities are live: their current
        # (non-restored) value is valid even if it has not changed since. A
        # change-only sensor must not hold PumpSteer in safe mode (#290).
        self._temperature_reported_after = (
            None if self.hass.is_running else dt_util.now()
        )
        self._temperature_unloaded = False
        await super().async_added_to_hass()

        self._remove_update_listener = self._config_entry.add_update_listener(
            self.async_options_update_listener
        )

        # Restore basic state (fake temp + attributes).
        last = await self.async_get_last_state()
        if last is not None:
            restored = safe_float(last.state)
            if restored is not None:
                self._state = restored
                self._attributes = {
                    key: value
                    for key, value in last.attributes.items()
                    if key != "friendly_name"
                }

        # Restore controller memory; the hold window is checked before use.
        extra = await self.async_get_last_extra_data()
        if extra is not None:
            data = extra.as_dict()
            try:
                self._thermal_model.restore_shadow(data.get("thermal_shadow"))
            except Exception:
                _LOGGER.exception("Could not restore thermal shadow diagnostics")
            # Older timestamps also record pre-brake/precool requests, so they
            # cannot prove that an expensive braking phase actually occurred.
            self._was_braking_last_cycle = data.get(_RESTORE_WAS_BRAKING) is True
            self._brake_ramp = (
                safe_float(data.get(_RESTORE_BRAKE_RAMP), 0.0, 1.0) or 0.0
            )
            raw_last_t = data.get(_RESTORE_BRAKE_LAST_T)
            raw_last_exp = data.get(_RESTORE_BRAKE_LAST_EXPENSIVE_T)
            try:
                self._brake_last_t = (
                    datetime.fromisoformat(raw_last_t) if raw_last_t else None
                )
            except (ValueError, TypeError):
                self._brake_last_t = None
            try:
                self._brake_last_expensive_t = (
                    datetime.fromisoformat(raw_last_exp) if raw_last_exp else None
                )
            except (ValueError, TypeError):
                self._brake_last_expensive_t = None
            raw_last_control = data.get(_RESTORE_LAST_CONTROL_T)
            try:
                self._last_control_t = (
                    datetime.fromisoformat(raw_last_control)
                    if raw_last_control
                    else None
                )
            except (ValueError, TypeError):
                self._last_control_t = None
            # Older stored data has no control timestamp; the brake clock is the
            # closest record of when PumpSteer last produced regular output.
            if self._last_control_t is None:
                self._last_control_t = self._brake_last_t
            clamp = safe_float(
                self._cfg().get("pid_integral_clamp", PID_INTEGRAL_CLAMP), 0.0
            )
            if clamp is not None:
                # Earlier versions only persisted brake history. A matching
                # regular-control snapshot can supply the missing PI/ramp data.
                attrs = self._attributes
                legacy = (
                    self._last_control_t is not None
                    and attrs.get("last_updated") == self._last_control_t.isoformat()
                    and attrs.get("status") == "ok"
                    and attrs.get("mode")
                    in (
                        MODE_PI,
                        MODE_PREHEAT,
                        MODE_PREBRAKE,
                        MODE_BRAKING,
                        MODE_BRAKE_HOLD,
                        MODE_HOLIDAY,
                        MODE_PRECOOL,
                        MODE_SUMMER,
                    )
                )
                integral = safe_float(
                    data.get("pi_integral", attrs.get("pi_i_term") if legacy else None),
                    -clamp,
                    clamp,
                )
                if integral is not None:
                    self._pi.restore_integral(integral)
                self._preheat_ramp = (
                    safe_float(
                        data.get(
                            "preheat_ramp",
                            attrs.get("preheat_factor") if legacy else None,
                        ),
                        0.0,
                        1.0,
                    )
                    or 0.0
                )
                previous = data.get(
                    "previous_aggressiveness",
                    attrs.get("aggressiveness") if legacy else None,
                )
                if type(previous) is int and 0 <= previous <= 5:
                    self._prev_aggressiveness = previous
            # Restored memory is only reused if the outage proves to be short.
            self._controller_held = True
        _LOGGER.debug(
            "PumpSteer restored brake state: ramp=%.3f last_t=%s last_exp=%s",
            self._brake_ramp,
            self._brake_last_t,
            self._brake_last_expensive_t,
        )

        saved_k = safe_float(self._attributes.get("thermal_k"))
        if saved_k is not None:
            if self._attributes.get("thermal_k_valid") is not False:
                self._thermal_model.restore_k(saved_k)
            self._thermal_model.restore_diagnostics(
                sample_count=self._attributes.get("thermal_k_samples", 0),
                fit_rmse=self._attributes.get("thermal_fit_rmse_c_per_hour"),
                learning_sessions=self._attributes.get("thermal_learning_sessions", 0),
                validated_sessions=self._attributes.get(
                    "thermal_validated_sessions", 0
                ),
                prediction_mae=self._attributes.get("thermal_prediction_mae_c"),
                validation_drop_count=self._attributes.get(
                    "thermal_validation_drop_count"
                ),
                validation_mean_drop=self._attributes.get(
                    "thermal_validation_mean_drop_c"
                ),
                last_prediction_error=self._attributes.get(
                    "thermal_last_prediction_error_c"
                ),
                last_session_duration_minutes=self._attributes.get(
                    "thermal_last_session_duration_minutes"
                ),
                last_session_actual_drop=self._attributes.get(
                    "thermal_last_session_actual_drop_c"
                ),
                last_session_predicted_drop=self._attributes.get(
                    "thermal_last_session_predicted_drop_c"
                ),
            )

        # Wait until Home Assistant is fully started before the first real update.
        # If HA is already running (for example on reload), update immediately.
        if self.hass.is_running:
            if self._temperature_reported_after is not None:
                # HA finished startup while restore data was being read.
                await self._handle_ha_started(None)
            else:
                await self.async_update()
                self.async_write_ha_state()
        else:
            self._set_starting_state()
            self._remove_start_listener = self.hass.bus.async_listen_once(
                "homeassistant_started", self._handle_ha_started
            )

    async def async_will_remove_from_hass(self) -> None:
        """Cancel options update listener on unload."""
        self._weather_cache.clear()
        self._temperature_unloaded = True
        self._clear_input_temperatures()
        async_dispatcher_send(self.hass, self._input_temperature_signal)
        if self._remove_start_listener is not None:
            self._remove_start_listener()
            self._remove_start_listener = None
        self._cancel_start_retry()
        if self._remove_update_listener is not None:
            self._remove_update_listener()
            self._remove_update_listener = None
        await super().async_will_remove_from_hass()

    async def async_options_update_listener(
        self, hass: HomeAssistant, entry: ConfigEntry
    ) -> None:
        """Handle updated options."""
        previous = self._last_entry_options
        current = dict(entry.options)
        self._last_entry_options = current
        changed = {
            key
            for key in previous.keys() | current.keys()
            if previous.get(key) != current.get(key)
        }
        if changed and all(key.startswith("hot_water_") for key in changed):
            return
        self._config_entry = entry
        weather_source = self._cfg().get("weather_entity")
        if weather_source != self._weather_source:
            self._weather_cache.clear()
            self._weather_source = weather_source
        if self._update_in_progress:
            self._options_update_pending = True
            return
        await self.async_update()

    async def _handle_ha_started(self, event) -> None:
        """Run when HA is fully started and entities are ready."""
        self._remove_start_listener = None
        if self._temperature_unloaded:
            return
        now = dt_util.now()
        fired = getattr(event, "time_fired", None)
        # Producers may report after the event but before this coroutine runs.
        self._temperature_reported_after = (
            fired
            if isinstance(fired, datetime)
            and fired.utcoffset() is not None
            and fired <= now
            else now
        )
        self._cancel_start_retry()
        self._remove_start_retry = async_track_time_interval(
            self.hass,
            self._async_startup_retry,
            timedelta(seconds=STARTUP_RETRY_SECONDS),
        )
        await self.async_update()
        self.async_write_ha_state()

    def _set_starting_state(self) -> None:
        """Publish a deliberate startup pause without issuing any output."""
        self._state = None
        self._attributes = {
            "mode": "starting",
            "status": "starting",
            "last_updated": dt_util.now().isoformat(),
        }

    def _cancel_start_retry(self) -> None:
        if self._remove_start_retry is not None:
            self._remove_start_retry()
            self._remove_start_retry = None

    async def _async_startup_retry(self, _now) -> None:
        """Retry startup until a complete qualified temperature snapshot exists."""
        if self._temperature_unloaded or self._update_in_progress:
            return
        await self.async_update()
        if not self._temperature_unloaded:
            self.async_write_ha_state()

    def _temperature_cutoff(self) -> Optional[datetime]:
        """Return the report-time cutoff for temperature inputs, if still active.

        During the startup delay no control or physical output is allowed.
        The cutoff is released once the delay has elapsed so change-only
        sensors qualify with their current non-restored value (#290).
        """
        cutoff = self._temperature_reported_after
        if cutoff is None:
            return None
        try:
            expired = dt_util.now() - cutoff >= timedelta(
                minutes=STARTUP_REPORT_GRACE_MINUTES
            )
        except TypeError:
            # Naive/aware mismatch: keep the conservative cutoff.
            return cutoff
        if not expired:
            return cutoff
        self._temperature_reported_after = None
        _LOGGER.info(
            "PumpSteer: startup report window (%d min) elapsed; "
            "using current non-restored temperature values",
            STARTUP_REPORT_GRACE_MINUTES,
        )
        return None

    def _cfg(self) -> Dict[str, Any]:
        return {**self._config_entry.data, **self._config_entry.options}

    def _read_entity(
        self,
        entity_id: str,
        default: Optional[float] = None,
    ) -> Optional[float]:
        return safe_float(get_state(self.hass, entity_id)) if entity_id else default

    def _number_entity_id(self, key: str) -> Optional[str]:
        """Look up entity_id for a PumpSteer NumberEntity by its unique_id."""
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(self.hass)
        return registry.async_get_entity_id(
            "number", DOMAIN, f"{self._config_entry.entry_id}_{key}"
        )

    def _preheat_enabled(self, cfg: Dict[str, Any]) -> bool:
        """Return True if preheat boost is enabled via UI switch or options fallback."""
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(
            "switch", DOMAIN, f"{self._config_entry.entry_id}_preheat_enabled"
        )

        if entity_id:
            state = self.hass.states.get(entity_id)
            if state is not None:
                return state.state == "on"

        return bool(cfg.get("preheat_boost_enabled", True))

    def _aggressiveness(self, cfg: Dict[str, Any]) -> int:
        value = self._helper_value_with_fallback(
            helper_key="aggressiveness",
            cfg=cfg,
            default=float(DEFAULT_AGGRESSIVENESS),
        )
        return max(0, min(5, int(round(float(value)))))

    def _house_inertia(self, cfg: Dict[str, Any]) -> float:
        value = self._helper_value_with_fallback(
            helper_key="house_inertia",
            cfg=cfg,
            default=float(DEFAULT_HOUSE_INERTIA),
        )
        return max(0.5, min(10.0, float(value)))

    def _set_helper_issue(self, helper_key: str, issue: str, message: str) -> None:
        """Warn once per helper issue and downgrade repeats to debug."""
        previous = self._helper_fallback_issues.get(helper_key)
        if previous != issue:
            _LOGGER.warning(message)
            self._helper_fallback_issues[helper_key] = issue
        else:
            _LOGGER.debug(message)

    def _clear_helper_issue(self, helper_key: str, entity_id: Optional[str]) -> None:
        """Log helper recovery once when a fallback issue clears."""
        previous = self._helper_fallback_issues.get(helper_key)
        if previous is not None:
            _LOGGER.info(
                "PumpSteer helper '%s' recovered and now uses %s",
                helper_key,
                entity_id or "configured option value",
            )
            self._helper_fallback_issues[helper_key] = None

    def _helper_value_with_fallback(
        self,
        helper_key: str,
        cfg: Dict[str, Any],
        default: float,
    ) -> float:
        """Read helper value with warn-once fallback logging."""
        cfg_raw = cfg.get(helper_key)
        if cfg_raw is not None:
            parsed_cfg = safe_float(cfg_raw)
            if parsed_cfg is not None:
                self._clear_helper_issue(helper_key, None)
                return parsed_cfg
            self._set_helper_issue(
                helper_key,
                "invalid_option",
                (
                    f"PumpSteer helper '{helper_key}' has invalid configured value "
                    f"'{cfg_raw}', falling back to default {default}"
                ),
            )
            return default

        entity_id = self._number_entity_id(helper_key)
        if not entity_id:
            self._set_helper_issue(
                helper_key,
                "missing_entity",
                (
                    f"PumpSteer helper '{helper_key}' has no number entity "
                    f"(entry_id={self._config_entry.entry_id}), falling back to default "
                    f"{default}"
                ),
            )
            return default

        state_obj = self.hass.states.get(entity_id)
        if state_obj is None:
            self._set_helper_issue(
                helper_key,
                "entity_not_found",
                (
                    f"PumpSteer helper '{helper_key}' entity '{entity_id}' not found, "
                    f"falling back to default {default}"
                ),
            )
            return default

        state_raw = state_obj.state
        if state_raw in ("unknown", "unavailable", None):
            self._set_helper_issue(
                helper_key,
                "temporarily_unavailable",
                (
                    f"PumpSteer helper '{helper_key}' entity '{entity_id}' is "
                    f"temporarily unavailable (state={state_raw}), falling back to "
                    f"default {default}"
                ),
            )
            return default

        parsed = safe_float(state_raw)
        if parsed is None:
            self._set_helper_issue(
                helper_key,
                "invalid_state",
                (
                    f"PumpSteer helper '{helper_key}' entity '{entity_id}' has invalid "
                    f"state '{state_raw}', falling back to default {default}"
                ),
            )
            return default

        self._clear_helper_issue(helper_key, entity_id)
        return parsed

    def _set_price_issue(self, issue: str, message: str) -> None:
        """Warn once per price issue and downgrade repeats to debug."""
        if self._price_issue != issue:
            _LOGGER.warning(message)
            self._price_issue = issue
        else:
            _LOGGER.debug(message)

    def _clear_price_issue(self, today_entity_id: str, tomorrow_entity_id: str) -> None:
        """Log price data recovery once when an issue clears."""
        if self._price_issue is not None:
            _LOGGER.info(
                "PumpSteer price data recovered for today='%s', tomorrow='%s'",
                today_entity_id,
                tomorrow_entity_id,
            )
            self._price_issue = None

    def _comfort_floor(self, target: float, aggressiveness: int) -> float:
        drop = COMFORT_FLOOR_BY_AGGRESSIVENESS[aggressiveness]
        return target - drop

    def _preheat_headroom(self, aggressiveness: int) -> float:
        """Return maximum indoor temperature headroom allowed for preheat."""
        return PREHEAT_HEADROOM_BY_AGGRESSIVENESS[aggressiveness]

    @staticmethod
    def _preheat_headroom_factor(
        indoor: float,
        target: float,
        headroom: float,
    ) -> float:
        """Return 0-1 preheat allowance based on remaining thermal headroom."""
        if headroom <= 0.0:
            return 0.0
        if indoor <= target:
            return 1.0

        ceiling = target + headroom
        if indoor >= ceiling:
            return 0.0

        return max(0.0, min(1.0, (ceiling - indoor) / headroom))

    def _brake_temp(self, outdoor: float, delta_c: Optional[float] = None) -> float:
        delta = delta_c if delta_c is not None else BRAKE_DELTA_C
        return min(max(outdoor + delta, MIN_FAKE_TEMP), MAX_FAKE_TEMP)

    def _compute_ramp_minutes(self, house_inertia: float) -> float:
        ramp = house_inertia * RAMP_SCALE
        return max(RAMP_MIN_MINUTES, min(RAMP_MAX_MINUTES, ramp))

    def _next_period_category(
        self,
        categories: List[str],
        current_slot: int,
        interval_minutes: int,
    ) -> Optional[str]:
        del interval_minutes
        next_slot = current_slot + 1
        if next_slot < len(categories):
            return categories[next_slot]
        return None

    def _minutes_until_expensive(
        self,
        categories: List[str],
        current_slot: int,
        interval_minutes: int,
        now: datetime,
    ) -> Optional[float]:
        for index in range(1, len(categories) - current_slot):
            if categories[current_slot + index] == PRICE_EXPENSIVE:
                minutes_into_slot = now.minute % interval_minutes
                minutes_left_in_slot = interval_minutes - minutes_into_slot
                minutes_total = minutes_left_in_slot + (index - 1) * interval_minutes
                return float(minutes_total)
        return None

    def _upcoming_expensive(
        self,
        categories: List[str],
        current_slot: int,
        lookahead_slots: int,
    ) -> bool:
        for index in range(
            current_slot + 1,
            min(len(categories), current_slot + lookahead_slots + 1),
        ):
            if categories[index] == PRICE_EXPENSIVE:
                return True
        return False

    async def _forecast_temps(self) -> Optional[List[float]]:
        cfg = self._cfg()
        weather_entity = cfg.get("weather_entity")
        price_entity = cfg.get("electricity_price_entity")

        if not weather_entity or not price_entity:
            if self._forecast_available_last is not False:
                _LOGGER.debug(
                    "PumpSteer forecast unavailable: %s",
                    (
                        "weather_entity not configured"
                        if not weather_entity
                        else "electricity_price_entity not configured"
                    ),
                )
                self._forecast_available_last = False
            return None

        from .forecast import async_build_forecast

        try:
            points = await async_build_forecast(
                self.hass,
                price_entity_id=price_entity,
                weather_entity_id=weather_entity,
                horizon_hours=PRECOOL_LOOKAHEAD,
                cache=self._weather_cache,
            )
        except Exception as err:
            if self._forecast_available_last is not False:
                _LOGGER.debug("PumpSteer forecast build failed: %s", err)
                self._forecast_available_last = False
            return None

        temps = [p.outdoor_temp for p in points if p.outdoor_temp is not None]
        available_now = bool(temps)

        if available_now != self._forecast_available_last:
            if available_now:
                _LOGGER.debug(
                    "PumpSteer forecast available (weather=%s, %d points)",
                    weather_entity,
                    len(temps),
                )
            else:
                _LOGGER.debug(
                    "PumpSteer forecast returned no usable temperatures "
                    "(weather=%s, price=%s)",
                    weather_entity,
                    price_entity,
                )
            self._forecast_available_last = available_now

        return temps if temps else None

    def _should_precool(
        self, summer_threshold: float, temps: Optional[List[float]]
    ) -> bool:
        if not temps:
            return False
        return any(temp >= summer_threshold + PRECOOL_MARGIN for temp in temps)

    def _forecast_is_cold(
        self, summer_threshold: float, temps: Optional[List[float]], hours: int = 6
    ) -> bool:
        if not temps:
            if PREHEAT_ON_MISSING_FORECAST:
                _LOGGER.debug(
                    "_forecast_is_cold: no forecast, assuming cold "
                    "(PREHEAT_ON_MISSING_FORECAST=True)"
                )
            else:
                _LOGGER.debug(
                    "_forecast_is_cold: no forecast, assuming not cold "
                    "(PREHEAT_ON_MISSING_FORECAST=False)"
                )
            return PREHEAT_ON_MISSING_FORECAST

        window = temps[:hours]
        cold_hours = sum(1 for temp in window if temp < summer_threshold)
        return cold_hours >= max(1, len(window) // 2)

    def _base_attrs(
        self,
        indoor: float,
        target: float,
        outdoor: float,
        price_category: str,
        aggressiveness: int,
        heating_demand_c: float = 0.0,
    ) -> Dict[str, Any]:
        """Return standard attributes included in all modes."""
        expected_drop = self._thermal_model.expected_drop_rate(indoor, outdoor)
        return {
            "heating_demand_c": round(heating_demand_c, 2),
            "indoor_temperature": indoor,
            "target_temperature": target,
            "outdoor_temperature": outdoor,
            "price_category": price_category,
            "current_price": (
                round(self._current_price, 4)
                if self._current_price is not None
                else None
            ),
            "current_price_unit": self._current_price_unit,
            "aggressiveness": aggressiveness,
            "p30": round(self._p30, 3),
            "p80": round(self._p80, 3),
            "pi_error_c": (
                round(self._last_pi_result.error, 3)
                if self._last_pi_result is not None
                else None
            ),
            "pi_p_term": (
                round(self._last_pi_result.p_term, 3)
                if self._last_pi_result is not None
                else None
            ),
            "pi_i_term": (
                round(self._last_pi_result.i_term, 3)
                if self._last_pi_result is not None
                else None
            ),
            "thermal_k": round(self._thermal_model.k, 4),
            "thermal_k_valid": self._thermal_model.is_valid,
            "thermal_k_samples": self._thermal_model.sample_count,
            "thermal_pending_samples": self._thermal_model.pending_samples,
            "thermal_confidence": round(self._thermal_model.confidence, 3),
            "thermal_confidence_percent": round(
                self._thermal_model.confidence * 100, 1
            ),
            "thermal_fit_rmse_c_per_hour": (
                round(self._thermal_model.fit_rmse, 3)
                if self._thermal_model.fit_rmse is not None
                else None
            ),
            "thermal_learning_active": self._thermal_learning_active,
            "thermal_learning_reason": self._thermal_learning_reason,
            "thermal_learning_sessions": self._thermal_model.learning_sessions,
            "thermal_validated_sessions": self._thermal_model.validated_sessions,
            "thermal_prediction_mae_c": (
                round(self._thermal_model.prediction_mae, 3)
                if self._thermal_model.prediction_mae is not None
                else None
            ),
            "thermal_validation_drop_count": self._thermal_model.validation_drop_count,
            "thermal_validation_mean_drop_c": (
                round(self._thermal_model.validation_mean_drop, 3)
                if self._thermal_model.validation_mean_drop is not None
                else None
            ),
            "thermal_relative_prediction_error": (
                round(self._thermal_model.relative_prediction_error, 2)
                if self._thermal_model.relative_prediction_error is not None
                else None
            ),
            "thermal_expected_drop_c_per_hour": (
                round(expected_drop, 3) if expected_drop is not None else None
            ),
            "thermal_last_prediction_error_c": (
                round(self._thermal_model.last_prediction_error, 3)
                if self._thermal_model.last_prediction_error is not None
                else None
            ),
            "thermal_last_session_duration_minutes": (
                round(self._thermal_model.last_session_duration_minutes, 1)
                if self._thermal_model.last_session_duration_minutes is not None
                else None
            ),
            "thermal_last_session_actual_drop_c": (
                round(self._thermal_model.last_session_actual_drop, 3)
                if self._thermal_model.last_session_actual_drop is not None
                else None
            ),
            "thermal_last_session_predicted_drop_c": (
                round(self._thermal_model.last_session_predicted_drop, 3)
                if self._thermal_model.last_session_predicted_drop is not None
                else None
            ),
        }

    def _report_shadow(
        self, reason: str, *observation, release: tuple[datetime, float] | None = None
    ) -> None:
        """Observe the completed control cycle without feeding results back."""
        model = self._thermal_model
        try:
            if release is not None:
                model.record_shadow_release(*release)
            if observation:
                model.observe_shadow(*observation)
            elif self._was_braking_last_cycle:
                model.interrupt_shadow(reason)
            else:
                model.end_shadow_episode(reason)
            self._attributes["thermal_shadow"] = model.shadow_summary()
        except Exception:
            _LOGGER.exception("Thermal shadow diagnostics failed")
            self._attributes["thermal_shadow"] = {"status": "diagnostic_error"}

    def _update_thermal_learning(
        self,
        *,
        active: bool,
        reason: str,
        now: datetime,
        indoor: float,
        outdoor: float,
    ) -> None:
        """Observe stable braking without changing the heat pump control path."""
        was_active = self._thermal_learning_active
        self._thermal_learning_active = active
        self._thermal_learning_reason = reason

        if not active:
            if self._thermal_model.validation_session_active:
                self._thermal_model.end_validation_session(now, indoor)
            return

        if not was_active:
            # Never infer the stable brake cooling rate from earlier PI/ramp history.
            self._thermal_model.reset_temp_history(now, indoor)

        if not self._thermal_model.validation_session_active:
            self._thermal_model.start_validation_session(now, indoor, outdoor)
        elif not self._thermal_model.update_validation_session(now, indoor, outdoor):
            # An interrupted session is discarded, then restarted next cycle.
            self._thermal_learning_reason = "observation_gap"

        self._thermal_model.collect_braking_sample(indoor, outdoor)

    async def _enter_safe_mode(
        self,
        reason: str,
        outdoor: Optional[float],
        now: datetime,
    ) -> None:
        self._thermal_model.cancel_validation_session()
        self._thermal_learning_active = False
        self._thermal_learning_reason = "safe_mode"
        if not self._safe_mode_warned:
            _LOGGER.warning(
                "PumpSteer entered SAFE MODE: %s — optimization paused",
                reason,
            )
            self._safe_mode_warned = True
            log_event("SAFE_MODE_ENTER", reason=reason)
        else:
            _LOGGER.debug("PumpSteer safe mode still active: %s", reason)

        if self._controller_state_expired(now):
            self._reset_controller_state(now)
            controller_state = "reset"
        else:
            # Short outage: freeze controller memory without integrating the
            # paused interval. Ramps keep their factor; their own dt caps keep
            # the first step after recovery small.
            self._pi.restart_clock(now)
            self._controller_held = True
            controller_state = "held"
        self._last_pi_result = None

        if outdoor is not None:
            self._state = round(outdoor, 1)
            self._attributes = {
                "mode": MODE_SAFE,
                "fake_outdoor_temperature": self._state,
                "status": f"safe_mode: {reason}",
                "last_updated": now.isoformat(),
                "outdoor_temperature": outdoor,
                "receiver_state": "unverified",
                "controller_state": controller_state,
            }
            await self._push_validated_temperature(
                outdoor, self._cfg(), {"real_outdoor_entity": outdoor}
            )
        else:
            self._state = None
            self._attributes = {
                "mode": MODE_SAFE,
                "status": f"safe_mode (no data): {reason}",
                "last_updated": now.isoformat(),
                "receiver_state": "unverified",
                "controller_state": controller_state,
            }

        self._report_shadow(
            "missing_sensor" if reason.startswith("Missing sensors:") else "safe_mode"
        )

    def _reset_controller_state(self, now: datetime) -> None:
        """Clear PI memory and brake/preheat ramps (clean controller start)."""
        self._pi.reset(now)
        self._pi_precool_paused = False
        self._brake_ramp = 0.0
        self._preheat_ramp = 0.0
        self._preheat_last_t = None
        self._brake_last_t = None
        self._brake_last_expensive_t = None
        self._was_braking_last_cycle = False
        self._controller_held = False

    def _controller_state_expired(self, now: datetime) -> bool:
        """Return True when safe mode has lasted too long to keep controller memory."""
        if self._last_control_t is None:
            return True
        try:
            if self._last_control_t.utcoffset() is None or now.utcoffset() is None:
                return True
            elapsed = now.timestamp() - self._last_control_t.timestamp()
        except (AttributeError, OverflowError, OSError, ValueError):
            return True
        # A large clock jump in either direction cannot prove a short outage.
        return elapsed < 0 or elapsed > _SAFE_MODE_STATE_HOLD_SECONDS

    def _clear_input_temperatures(self) -> None:
        self._input_temperatures = {}
        self._input_temperature_attributes = {}

    def _validate_temperature_inputs(
        self, cfg, expected, *, refresh=False
    ) -> _TemperatureValidation:
        """Distinguish source invalidation from movement of qualified readings.

        Before control is calculated, refresh valid values without using an
        obsolete snapshot. During dispatch, numeric movement can invalidate a
        pending command without invalidating the controller's inputs.
        """
        current_cfg = self._cfg()
        if self._temperature_unloaded or current_cfg != cfg:
            _LOGGER.debug(
                "Temperature validation interrupted by unload or options change"
            )
            return _TemperatureValidation.INVALID
        cutoff = self._temperature_cutoff()

        refreshed = {}
        updated = False
        for key, value in expected.items():
            if value is None:
                return _TemperatureValidation.INVALID
            if key == "indoor_temp_entity":
                reading = read_indoor_temperature(self.hass, current_cfg, cutoff)
                current_val = reading.temperature
                if (
                    self._indoor_source_identity is not None
                    and reading.source_identity != self._indoor_source_identity
                ):
                    _LOGGER.debug("Temperature validation: indoor source mix changed")
                    return _TemperatureValidation.INVALID
            elif (
                key == OUTDOOR_PRIMARY_KEY and outdoor_mode(cfg) != OUTDOOR_MODE_SENSOR
            ):
                pair = read_pair_temperature(
                    self.hass, cfg, self._outdoor_selected_sensor, cutoff
                )
                weather = read_weather_temperature(
                    self.hass, cfg.get(WEATHER_ENTITY_KEY), cutoff
                )
                # A lost contributing source must not be hidden by an unchanged
                # weighted average. Source selection is made on the next cycle.
                identity = self._outdoor_source_identity or ()
                if (self._outdoor_selected_sensor in identity and pair is None) or (
                    cfg.get(WEATHER_ENTITY_KEY) in identity and weather is None
                ):
                    _LOGGER.debug("Temperature validation: outdoor source lost")
                    return _TemperatureValidation.INVALID
                current_val = combine_outdoor_temperature(
                    outdoor_mode(cfg),
                    pair,
                    weather,
                    bool(self._outdoor_weather_active),
                    outdoor_weights(cfg),
                )
            elif key == OUTDOOR_PRIMARY_KEY and (
                cfg.get(OUTDOOR_BACKUP_KEY) or current_cfg.get(OUTDOOR_BACKUP_KEY)
            ):
                active = self._outdoor_active_entity
                if active is None:
                    return _TemperatureValidation.INVALID
                current_val = (
                    read_backup_temperature(self.hass, active, cutoff)
                    if active == cfg.get(OUTDOOR_BACKUP_KEY)
                    else get_temperature(self.hass, active, cutoff)
                )
            else:
                current_val = get_temperature(self.hass, cfg.get(key), cutoff)
            if current_val is None:
                _LOGGER.debug(
                    "Temperature validation: %s is unavailable or invalid", key
                )
                return _TemperatureValidation.INVALID
            if not math.isclose(
                current_val,
                value,
                rel_tol=0.0,
                abs_tol=TEMPERATURE_UPDATE_TOLERANCE_C + 1e-9,
            ):
                _LOGGER.debug(
                    "Temperature validation: %s changed from %s to %s",
                    key,
                    value,
                    current_val,
                )
                # Finish validating every input: a numeric change must not
                # hide a simultaneous invalid reading or source change.
                updated = True
            refreshed[key] = current_val
        if refresh:
            expected.update(refreshed)
            return _TemperatureValidation.VALID
        return (
            _TemperatureValidation.UPDATED if updated else _TemperatureValidation.VALID
        )

    def _read_outdoor(self, cfg, cutoff, *, recheck=False):
        """Read and track the currently qualified outdoor sources."""
        outdoor_reading = read_outdoor_temperature(
            self.hass,
            cfg,
            cutoff,
            previous_active=self._outdoor_selected_sensor,
            previous_primary=self._outdoor_primary_entity,
            # A second read in the same control cycle must not count as a
            # second healthy cycle when a preferred sensor is recovering.
            recovery_count=max(0, self._outdoor_primary_recovery - int(recheck)),
            previous_weather_active=self._outdoor_weather_active,
            weather_recovery_count=max(
                0, self._outdoor_weather_recovery - int(recheck)
            ),
        )
        if (
            self._outdoor_source_identity
            and outdoor_reading.source_identity != self._outdoor_source_identity
        ):
            self._thermal_model.cancel_validation_session()
            self._report_shadow("outdoor_source_changed")
        self._outdoor_source_identity = outdoor_reading.source_identity
        self._outdoor_selected_sensor = outdoor_reading.selected_sensor
        self._outdoor_weather_active = (
            outdoor_reading.weather_active
            if outdoor_reading.mode != OUTDOOR_MODE_SENSOR
            else None
        )
        self._outdoor_weather_recovery = outdoor_reading.weather_recovery_count
        self._outdoor_active_entity = outdoor_reading.active_entity
        self._outdoor_primary_entity = outdoor_reading.primary_entity
        self._outdoor_primary_recovery = outdoor_reading.primary_recovery_count
        return outdoor_reading

    async def _temperature_interrupted(self, cfg, *, before_dispatch=False) -> None:
        self._clear_input_temperatures()
        # Options invalidation is retried; it must not reset PI/ramp history.
        if self._cfg() != cfg:
            return
        # Before any output starts, a new qualified outdoor snapshot can be
        # used for passthrough. Never reauthorize a partially dispatched cycle.
        outdoor = None
        if before_dispatch and not self._temperature_unloaded:
            outdoor = self._read_outdoor(
                cfg, self._temperature_cutoff(), recheck=True
            ).temperature
        # No receiver reset/bypass is implied: its physical fallback is unknown.
        await self._enter_safe_mode(
            "Temperature inputs changed during update", outdoor, dt_util.now()
        )
        self._attributes["temperature_input_status"] = "interrupted"

    async def _push_validated_temperature(self, fake_temp, cfg, expected) -> None:
        if not cfg.get("ohmigo_entity") and not cfg.get("modbus_service"):
            return
        validation = _TemperatureValidation.VALID

        def check():
            nonlocal validation
            current = self._validate_temperature_inputs(cfg, expected)
            # Never revive an invalidated command, even if a reading returns
            # to its old value. Continue checking for hard invalidation after
            # numeric drift so that real source loss still enters Safe Mode.
            if current is _TemperatureValidation.INVALID:
                validation = current
            elif validation is _TemperatureValidation.VALID:
                validation = current
            return validation is _TemperatureValidation.VALID

        if check():
            self._ohmigo_last_push = await async_push_ohmigo(
                self.hass,
                self._config_entry,
                fake_temp,
                self._ohmigo_last_push,
                temperature_check=check,
                active_outdoor=self._outdoor_active_entity,
            )
        check()
        if validation is _TemperatureValidation.INVALID:
            await self._temperature_interrupted(cfg)
        elif validation is _TemperatureValidation.UPDATED:
            # The calculation used qualified inputs. Keep its mode, numeric
            # value and PI/ramp history, but do not claim a verified receiver
            # or retry an obsolete setpoint during this dispatch.
            self._attributes["temperature_input_status"] = "updated_during_dispatch"
            self._attributes["receiver_state"] = "unverified"
            if self._attributes.get("mode") != MODE_SAFE:
                self._attributes["status"] = "temperature_updated_during_dispatch"
            _LOGGER.debug(
                "Temperature updated during dispatch; next calculation will use live inputs"
            )

    def _update_brake_ramp(
        self,
        brake_requested: bool,
        now: datetime,
        ramp_in: float,
        ramp_out: float,
        hold_minutes: float = BRAKE_HOLD_MINUTES,
    ) -> float:
        """Update brake ramp factor with optional hold time.

        dt_seconds is capped to _BRAKE_RAMP_MAX_DT_SECONDS (60 s) so that a
        long gap between polling cycles — e.g. at a mode transition or after an
        HA restart — never causes a large jump in brake_ramp in a single step.
        This applies equally to ramp-in and ramp-out.
        """
        if self._brake_last_t is None:
            dt_seconds = _BRAKE_RAMP_MAX_DT_SECONDS
        else:
            dt_seconds = max((now - self._brake_last_t).total_seconds(), 1.0)
            dt_seconds = min(dt_seconds, _BRAKE_RAMP_MAX_DT_SECONDS)

        self._brake_last_t = now

        if brake_requested:
            self._brake_last_expensive_t = now
            rate = 1.0 / (ramp_in * 60.0)
            self._brake_ramp += dt_seconds * rate
        else:
            hold_active = (
                self._brake_last_expensive_t is not None
                and (now - self._brake_last_expensive_t).total_seconds()
                < hold_minutes * 60.0
            )
            if not hold_active:
                rate = 1.0 / (ramp_out * 60.0)
                self._brake_ramp -= dt_seconds * rate

        self._brake_ramp = max(0.0, min(1.0, self._brake_ramp))
        return self._brake_ramp

    def _update_preheat_ramp(
        self,
        preheat_requested: bool,
        ramp_in: float,
        ramp_out: float,
        dt_seconds: float = 60.0,
    ) -> float:
        """Update preheat ramp factor for smooth preheat entry and exit."""
        elapsed_minutes = max(0.0, min(dt_seconds, _PREHEAT_RAMP_MAX_DT_SECONDS)) / 60.0
        step_up = elapsed_minutes / max(ramp_in, 1.0)
        step_down = elapsed_minutes / max(ramp_out, 1.0)

        if preheat_requested:
            self._preheat_ramp += step_up
        else:
            self._preheat_ramp -= step_down

        self._preheat_ramp = max(0.0, min(1.0, self._preheat_ramp))
        return self._preheat_ramp

    def _pi_output(
        self,
        target: float,
        indoor: float,
        outdoor: float,
        now: datetime,
        cfg: Dict[str, Any],
        freeze_integral: bool = False,
    ) -> float:
        """Compute heating demand from the PI controller."""
        kp = float(cfg.get("pid_kp", PID_KP))
        ki = float(cfg.get("pid_ki", PID_KI))
        kd = float(cfg.get("pid_kd", PID_KD))
        integral_clamp = float(cfg.get("pid_integral_clamp", PID_INTEGRAL_CLAMP))
        output_clamp = float(cfg.get("pid_output_clamp", PID_OUTPUT_CLAMP))

        result = self._pi.compute(
            target_temp=target,
            indoor_temp=indoor,
            outdoor_temp=outdoor,
            aggressiveness=1.0,
            update_time=now,
            braking_active=freeze_integral or self._pi_precool_paused,
            kp=kp,
            ki=ki,
            kd=kd,
            feedforward_bias=0.0,
            integral_clamp=integral_clamp,
            output_clamp=output_clamp,
            min_fake_temp=MIN_FAKE_TEMP,
            max_fake_temp=MAX_FAKE_TEMP,
            brake_behavior="freeze",
            decay_per_minute_on_brake=0.98,
        )

        self._pi_precool_paused = False
        self._last_pi_result = result
        return -result.offset

    async def async_update(self) -> None:
        """Update sensor state."""
        # Options/startup invoke this directly, outside HA's polling update guard.
        if self._update_in_progress:
            return
        self._update_in_progress = True
        try:
            while True:
                self._options_update_pending = False
                self._clear_input_temperatures()
                try:
                    if self._temperature_unloaded:
                        return
                    if (
                        not getattr(self.hass, "is_running", True)
                        or self._remove_start_listener is not None
                        or self._temperature_cutoff() is not None
                    ):
                        self._set_starting_state()
                        return
                    await self._do_update()
                    if all(
                        self._input_temperatures.get(key) is not None
                        for key in ("indoor_temperature", "outdoor_temperature")
                    ):
                        self._cancel_start_retry()
                except Exception as err:
                    self._clear_input_temperatures()
                    self._thermal_model.cancel_validation_session()
                    self._thermal_learning_active = False
                    self._thermal_learning_reason = "update_error"
                    _LOGGER.exception("PumpSteer update failed: %s", err)
                    self._last_pi_result = None
                    self._state = None
                    self._attributes = {
                        "mode": MODE_ERROR,
                        "status": "error",
                        "receiver_state": "unverified",
                        "last_error": str(err),
                        "last_updated": dt_util.now().isoformat(),
                    }
                    self._report_shadow("update_error")
                if not self._options_update_pending:
                    break
        except asyncio.CancelledError:
            self._clear_input_temperatures()
            raise
        finally:
            self._update_in_progress = False
            async_dispatcher_send(self.hass, self._input_temperature_signal)

    async def _do_update(self) -> None:
        """Run the main control state machine."""
        now = dt_util.now()
        # Memory held through an outage (or restored after a restart) is reused
        # only if regular control resumes within the hold window.
        if self._controller_held and self._controller_state_expired(now):
            self._reset_controller_state(now)
        # Advance the clock on every control cycle, including branches that
        # pause the preheat ramp. Never count a backwards clock interval twice.
        preheat_dt_seconds = 60.0
        if self._preheat_last_t is not None:
            preheat_dt_seconds = max(
                0.0, now.timestamp() - self._preheat_last_t.timestamp()
            )
        if self._preheat_last_t is None or preheat_dt_seconds > 0.0:
            self._preheat_last_t = now
        cfg = self._cfg()

        cutoff = self._temperature_cutoff()
        indoor_reading = read_indoor_temperature(self.hass, cfg, cutoff)
        indoor = indoor_reading.temperature
        if (
            self._indoor_source_identity is not None
            and indoor_reading.source_identity != self._indoor_source_identity
        ):
            self._thermal_model.cancel_validation_session()
            self._thermal_model.record_temp(now, None)
        self._indoor_source_identity = indoor_reading.source_identity
        outdoor_reading = self._read_outdoor(cfg, cutoff)
        outdoor = outdoor_reading.temperature
        self._input_temperatures = {
            "indoor_temperature": indoor,
            "outdoor_temperature": outdoor,
        }
        self._input_temperature_attributes = {
            "outdoor_temperature": outdoor_reading.entity_attributes,
            "indoor_temperature": indoor_reading.entity_attributes,
        }
        target = self._helper_value_with_fallback(
            helper_key="target_temperature",
            cfg=cfg,
            default=float(DEFAULT_TARGET_TEMP),
        )
        summer_threshold = self._helper_value_with_fallback(
            helper_key="summer_threshold",
            cfg=cfg,
            default=float(DEFAULT_SUMMER_THRESHOLD),
        )
        aggressiveness = self._aggressiveness(cfg)
        house_inertia = self._house_inertia(cfg)

        if indoor is None or outdoor is None:
            self._thermal_model.record_temp(now, indoor)
            missing = []
            if indoor is None:
                missing.append(
                    f"indoor sensor '{cfg.get('indoor_temp_entity') or 'not configured'}'"
                )
            if outdoor is None:
                if outdoor_reading.mode != OUTDOOR_MODE_SENSOR:
                    sources = [
                        entity
                        for entity in (
                            outdoor_reading.weather_entity,
                            outdoor_reading.primary_entity,
                            outdoor_reading.backup_entity,
                        )
                        if entity
                    ]
                    missing.append(
                        "outdoor sources "
                        + (
                            ", ".join(f"'{entity}'" for entity in sources)
                            if sources
                            else "'not configured'"
                        )
                    )
                elif outdoor_reading.backup_entity:
                    missing.append(
                        f"outdoor sensors '{outdoor_reading.primary_entity}' "
                        f"and '{outdoor_reading.backup_entity}'"
                    )
                else:
                    outdoor_id = cfg.get(OUTDOOR_PRIMARY_KEY) or "not configured"
                    missing.append(f"outdoor sensor '{outdoor_id}'")
            await self._enter_safe_mode(
                "Missing sensors: " + ", ".join(missing),
                outdoor,
                now,
            )
            return

        holiday = await async_update_holiday(
            self.hass, self._config_entry.entry_id, self._config_entry
        )
        if holiday:
            target = HOLIDAY_TEMP

        prices, categories, interval_minutes, current_slot = await self._get_prices(
            cfg,
            now,
        )
        self._price_plan = self._build_price_plan(
            prices, categories, interval_minutes, current_slot, now
        )

        expected = {"indoor_temp_entity": indoor, "real_outdoor_entity": outdoor}
        if (
            self._validate_temperature_inputs(cfg, expected, refresh=True)
            is _TemperatureValidation.INVALID
        ):
            await self._temperature_interrupted(cfg, before_dispatch=True)
            return
        indoor = expected["indoor_temp_entity"]
        outdoor = expected["real_outdoor_entity"]
        self._input_temperatures.update(
            indoor_temperature=indoor, outdoor_temperature=outdoor
        )

        if not prices:
            self._thermal_model.record_temp(now, indoor)
            today_entity_id = cfg.get("electricity_price_entity") or "not configured"
            tomorrow_entity_id = cfg.get("price_tomorrow_entity") or today_entity_id
            await self._enter_safe_mode(
                f"No price data from today='{today_entity_id}', "
                f"tomorrow='{tomorrow_entity_id}'",
                outdoor,
                now,
            )
            return

        current_cat = categories[current_slot] if categories else PRICE_NORMAL

        lookahead_slots = max(
            1,
            math.ceil((PRICE_LOOKAHEAD_HOURS * 60) / max(interval_minutes, 1)),
        )

        # ramp_in/out derived directly from house_inertia — independent of price jump.
        # Higher thermal mass = longer ramp, giving a heavier house more time to respond.
        upcoming = self._upcoming_expensive(categories, current_slot, lookahead_slots)
        ramp_in = self._compute_ramp_minutes(house_inertia)
        ramp_out = max(RAMP_MIN_MINUTES, ramp_in * RAMP_OUT_FACTOR)

        comfort_floor = self._comfort_floor(target, aggressiveness)
        self._weather_cache.begin_cycle()
        forecast_temps = await self._forecast_temps()

        # Compute ThermalOutlook for preheat gating (block 5b).
        # Reuses the same weather entity already used by _forecast_temps.
        self._last_outlook = None
        _outlook_points = []
        _cfg_weather = cfg.get("weather_entity")
        _cfg_price = cfg.get("electricity_price_entity")
        if _cfg_weather and _cfg_price:
            try:
                from .forecast import async_build_forecast, analyze_thermal_outlook

                _outlook_points = await async_build_forecast(
                    self.hass,
                    price_entity_id=_cfg_price,
                    weather_entity_id=_cfg_weather,
                    horizon_hours=24,
                    cache=self._weather_cache,
                )
                self._last_outlook = analyze_thermal_outlook(
                    _outlook_points,
                    summer_threshold=summer_threshold,
                )
            except Exception as _err:
                _LOGGER.debug("ThermalOutlook computation failed: %s", _err)

        if (
            self._validate_temperature_inputs(cfg, expected, refresh=True)
            is _TemperatureValidation.INVALID
        ):
            await self._temperature_interrupted(cfg, before_dispatch=True)
            return
        indoor = expected["indoor_temp_entity"]
        outdoor = expected["real_outdoor_entity"]
        self._input_temperatures.update(
            indoor_temperature=indoor, outdoor_temperature=outdoor
        )
        comfort_floor_reached = indoor < comfort_floor
        self._thermal_model.record_temp(now, indoor)

        # 1. Summer mode.
        if outdoor >= summer_threshold:
            self._update_thermal_learning(
                active=False,
                reason="summer_mode",
                now=now,
                indoor=indoor,
                outdoor=outdoor,
            )
            self._pi.reset(now)
            self._pi_precool_paused = False
            self._last_pi_result = None
            self._brake_ramp = 0.0
            self._preheat_ramp = 0.0
            self._preheat_last_t = None
            self._brake_last_t = None
            self._brake_last_expensive_t = None
            self._was_braking_last_cycle = False

            fake_temp = outdoor
            await self._set_state(
                fake_temp,
                MODE_SUMMER,
                {
                    **self._base_attrs(
                        indoor,
                        target,
                        outdoor,
                        current_cat,
                        aggressiveness,
                    ),
                    "summer_threshold": summer_threshold,
                },
                now,
            )
            return

        # 2. Precool.
        if self._should_precool(summer_threshold, forecast_temps):
            self._update_thermal_learning(
                active=False,
                reason="precool",
                now=now,
                indoor=indoor,
                outdoor=outdoor,
            )
            # Keep PI memory and its clock current, but do not use its output.
            self._pi_output(target, indoor, outdoor, now, cfg, freeze_integral=True)
            # The interval until the first resume also belongs to precool.
            self._pi_precool_paused = True
            brake_temp = self._brake_temp(outdoor)
            factor = self._update_brake_ramp(
                True,
                now,
                ramp_in=10.0,
                ramp_out=20.0,
            )
            fake_temp = outdoor + (brake_temp - outdoor) * factor
            fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, fake_temp))
            self._last_pi_result = None

            await self._set_state(
                fake_temp,
                MODE_PRECOOL,
                {
                    **self._base_attrs(
                        indoor,
                        target,
                        outdoor,
                        current_cat,
                        aggressiveness,
                    ),
                    "brake_factor": round(factor, 3),
                },
                now,
            )
            return

        # 3. Aggressiveness 0 -> pure PI, no price logic.
        if aggressiveness == 0:
            self._update_thermal_learning(
                active=False,
                reason="price_control_disabled",
                now=now,
                indoor=indoor,
                outdoor=outdoor,
            )
            if self._prev_aggressiveness != 0:
                _LOGGER.debug(
                    "Aggressiveness changed to 0 (was %s): resetting PI integral once",
                    self._prev_aggressiveness,
                )
                self._pi.reset(now)
                self._pi_precool_paused = False
                self._last_pi_result = None
                self._brake_ramp = 0.0
                self._preheat_ramp = 0.0
                self._preheat_last_t = None
                self._brake_last_t = None
                self._brake_last_expensive_t = None
                self._was_braking_last_cycle = False

            self._prev_aggressiveness = 0

            demand = self._pi_output(target, indoor, outdoor, now, cfg)
            fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - demand))

            await self._set_state(
                fake_temp,
                MODE_PI,
                {
                    **self._base_attrs(indoor, target, outdoor, current_cat, 0, demand),
                    "note": "Price control disabled (aggressiveness=0)",
                },
                now,
            )
            return

        self._prev_aggressiveness = aggressiveness

        # 4. Braking during expensive period.
        if current_cat == PRICE_EXPENSIVE:
            brake_delta = float(cfg.get("brake_delta_c", BRAKE_DELTA_C))
            brake_hold = float(cfg.get("brake_hold_minutes", BRAKE_HOLD_MINUTES))

            if comfort_floor_reached:
                _LOGGER.info(
                    "Comfort floor reached (%.1f < %.1f), releasing brake",
                    indoor,
                    comfort_floor,
                )
                log_event(
                    "COMFORT_FLOOR_RELEASE",
                    indoor=round(indoor, 1),
                    floor=round(comfort_floor, 1),
                )
                brake_requested = False
                brake_hold = 0.0
            else:
                brake_requested = True

            factor = self._update_brake_ramp(
                brake_requested,
                now,
                ramp_in,
                ramp_out,
                hold_minutes=brake_hold,
            )

            if factor > 0.0:
                pi_demand = self._pi_output(
                    target,
                    indoor,
                    outdoor,
                    now,
                    cfg,
                    freeze_integral=True,
                )

                # Learn only from actual, stable heating-season price braking.
                # Ramp-in, comfort-floor release and precooling are not training.
                learning_active = (
                    brake_requested
                    and factor >= 0.75
                    and outdoor <= summer_threshold - 2.0
                    and indoor - outdoor >= 2.0
                )
                if learning_active:
                    learning_reason = "active"
                elif not brake_requested:
                    learning_reason = "comfort_floor"
                elif factor < 0.75:
                    learning_reason = "brake_ramp_not_stable"
                elif outdoor > summer_threshold - 2.0:
                    learning_reason = "outdoor_too_warm"
                else:
                    learning_reason = "small_indoor_outdoor_difference"
                self._update_thermal_learning(
                    active=learning_active,
                    reason=learning_reason,
                    now=now,
                    indoor=indoor,
                    outdoor=outdoor,
                )

                # Mark that this cycle had active braking so we can fit the thermal
                # model once the brake phase has fully ended.
                self._was_braking_last_cycle = True
                pi_fake = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - pi_demand))
                brake_temp = self._brake_temp(outdoor, delta_c=brake_delta)
                fake_temp = pi_fake + (brake_temp - pi_fake) * factor
                mode = MODE_BRAKING
            else:
                self._update_thermal_learning(
                    active=False,
                    reason="brake_inactive",
                    now=now,
                    indoor=indoor,
                    outdoor=outdoor,
                )
                # Brake phase has ended before this branch. Fit the thermal model only
                # once, using the samples collected during the completed brake phase.
                if self._was_braking_last_cycle:
                    if self._thermal_model.should_refit():
                        self._thermal_model.fit()
                    self._was_braking_last_cycle = False

                pi_demand = self._pi_output(target, indoor, outdoor, now, cfg)
                fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - pi_demand))
                mode = MODE_PI

            fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, fake_temp))
            price_offset_c = fake_temp - pi_fake if mode == MODE_BRAKING else 0.0

            await self._set_state(
                fake_temp,
                mode,
                {
                    **self._base_attrs(
                        indoor,
                        target,
                        outdoor,
                        current_cat,
                        aggressiveness,
                    ),
                    "price_offset_c": round(price_offset_c, 2),
                    "brake_factor": round(factor, 3),
                    "comfort_floor_c": round(comfort_floor, 2),
                    "ramp_in_minutes": round(ramp_in, 1),
                    "ramp_out_minutes": round(ramp_out, 1),
                },
                now,
            )
            if self._thermal_learning_active:
                self._report_shadow(
                    "active",
                    now,
                    indoor,
                    outdoor,
                    _outlook_points,
                    factor,
                    brake_delta,
                    comfort_floor,
                )
            return

        # The price brake is over; close the last stable learning session.
        # This runs before any pre-brake, preheat or normal-mode early return.
        self._update_thermal_learning(
            active=False,
            reason="price_not_expensive",
            now=now,
            indoor=indoor,
            outdoor=outdoor,
        )

        # 5. Pre-brake / preheating before expensive period.
        #
        # These are two distinct behaviours with different trigger conditions:
        #
        # 5a. Pre-brake — pure price signal.
        #     Ramp the brake in during the window before the expensive slot so
        #     the brake is already engaged the moment the slot starts.
        #     Weather data is irrelevant here: if the price is going expensive,
        #     we brake regardless of outdoor temperature.
        #
        # 5b. Preheat-boost — forecast signal.
        #     While prices are still normal and an expensive period is coming,
        #     heat extra so the house has thermal mass to draw on.
        #     Only makes sense when it is actually cold outside — boosting in
        #     warm weather wastes energy without benefit.

        # Bridge window scales with house inertia: if the next expensive period
        # starts before a full ramp-out + ramp-in could complete, releasing the
        # brake only causes oscillation. brake_hold_minutes acts as the floor.
        brake_hold = max(
            float(cfg.get("brake_hold_minutes", BRAKE_HOLD_MINUTES)),
            ramp_in + ramp_out,
        )
        minutes_until_expensive = (
            self._minutes_until_expensive(
                categories,
                current_slot,
                interval_minutes,
                now,
            )
            if upcoming
            else None
        )

        # Bridge only a genuinely short price dip between brake periods.
        # The bridge is price-only and must never override the comfort floor.
        bridge_short_dip = (
            upcoming
            and self._was_braking_last_cycle
            and minutes_until_expensive is not None
            and minutes_until_expensive <= brake_hold
            and self._brake_ramp > 0.0
            and not comfort_floor_reached
        )

        if upcoming:
            # 5a. Pre-brake: engage ramp when expensive is within ramp_in window.
            if (
                minutes_until_expensive is not None
                and minutes_until_expensive <= ramp_in
                and not comfort_floor_reached
                and not bridge_short_dip
            ):
                factor = self._update_brake_ramp(True, now, ramp_in, ramp_out)
                pi_demand = self._pi_output(
                    target,
                    indoor,
                    outdoor,
                    now,
                    cfg,
                    freeze_integral=True,
                )
                pi_fake = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - pi_demand))
                brake_temp = self._brake_temp(outdoor)
                fake_temp = pi_fake + (brake_temp - pi_fake) * factor
                fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, fake_temp))

                await self._set_state(
                    fake_temp,
                    MODE_PREBRAKE,
                    {
                        **self._base_attrs(
                            indoor,
                            target,
                            outdoor,
                            current_cat,
                            aggressiveness,
                        ),
                        "price_offset_c": round(fake_temp - pi_fake, 2),
                        "brake_factor": round(factor, 3),
                        "ramp_in_minutes": round(ramp_in, 1),
                        "minutes_until_expensive": round(minutes_until_expensive, 0),
                        "upcoming_expensive": True,
                    },
                    now,
                )
                return

            # 5b. Preheat-boost: heat extra while still cheap, only when cold.
            # Uses ThermalOutlook.preheat_worthwhile to gate the decision, and
            # preheat_strength to scale the boost — colder night = stronger boost.
            # Falls back to _forecast_is_cold if ThermalOutlook is unavailable.
            outlook_worthwhile = (
                self._last_outlook is not None and self._last_outlook.preheat_worthwhile
            )
            forecast_cold_fallback = (
                self._last_outlook is None
                and self._forecast_is_cold(
                    summer_threshold,
                    forecast_temps,
                    hours=PRICE_LOOKAHEAD_HOURS,
                )
            )
            preheat_headroom = self._preheat_headroom(aggressiveness)
            preheat_ceiling = target + preheat_headroom
            headroom_factor = self._preheat_headroom_factor(
                indoor,
                target,
                preheat_headroom,
            )

            if (
                not bridge_short_dip
                and (outlook_worthwhile or forecast_cold_fallback)
                and self._preheat_enabled(cfg)
                and headroom_factor > 0.0
            ):
                # Preheat replaces the brake output, so the old phase is over.
                # Do not let its hidden ramp revive as a later short-dip hold.
                self._brake_ramp = 0.0
                self._brake_last_t = None
                self._brake_last_expensive_t = None
                if self._was_braking_last_cycle:
                    if self._thermal_model.should_refit():
                        self._thermal_model.fit()
                    self._was_braking_last_cycle = False

                preheat_factor = self._update_preheat_ramp(
                    True,
                    ramp_in=max(ramp_in, 10.0),
                    ramp_out=max(ramp_out, 10.0),
                    dt_seconds=preheat_dt_seconds,
                )

                base_demand = self._pi_output(target, indoor, outdoor, now, cfg)
                strength = (
                    self._last_outlook.preheat_strength
                    if self._last_outlook is not None
                    else 1.0
                )
                boost = PREHEAT_BOOST_C * preheat_factor * strength * headroom_factor
                boosted_demand = base_demand + boost
                fake_temp = max(
                    MIN_FAKE_TEMP,
                    min(MAX_FAKE_TEMP, outdoor - boosted_demand),
                )
                base_fake = max(
                    MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - base_demand)
                )

                await self._set_state(
                    fake_temp,
                    MODE_PREHEAT,
                    {
                        **self._base_attrs(
                            indoor,
                            target,
                            outdoor,
                            current_cat,
                            aggressiveness,
                            boosted_demand,
                        ),
                        "price_offset_c": round(fake_temp - base_fake, 2),
                        "preheat_enabled": self._preheat_enabled(cfg),
                        "preheat_boost_c": round(boost, 2),
                        "preheat_factor": round(preheat_factor, 3),
                        "preheat_strength": round(strength, 2),
                        "preheat_headroom_c": round(preheat_headroom, 2),
                        "preheat_ceiling_c": round(preheat_ceiling, 2),
                        "preheat_headroom_factor": round(headroom_factor, 3),
                        "brake_factor": 0.0,
                        "minutes_until_expensive": (
                            round(minutes_until_expensive, 0)
                            if minutes_until_expensive is not None
                            else None
                        ),
                        "upcoming_expensive": True,
                    },
                    now,
                )
                return

        if bridge_short_dip and not self._bridge_short_dip_active:
            log_event(
                "BRIDGE_SHORT_DIP_START",
                brake_factor=round(self._brake_ramp, 3),
                minutes_until_expensive=round(minutes_until_expensive, 1),
                bridge_limit_minutes=round(brake_hold, 1),
            )
        elif not bridge_short_dip and self._bridge_short_dip_active:
            log_event(
                "BRIDGE_SHORT_DIP_END",
                brake_factor=round(self._brake_ramp, 3),
            )
        self._bridge_short_dip_active = bridge_short_dip

        # 6. Normal PI control.
        # A genuine short dip holds the current brake factor unchanged. Longer
        # gaps ramp out immediately so a distant expensive period cannot keep
        # the heat pump unnecessarily braked for hours.

        self._update_preheat_ramp(
            False,
            ramp_in=max(ramp_in, 10.0),
            ramp_out=max(ramp_out, 10.0),
            dt_seconds=preheat_dt_seconds,
        )

        preheat_headroom = self._preheat_headroom(aggressiveness)
        preheat_ceiling = target + preheat_headroom
        headroom_factor = self._preheat_headroom_factor(
            indoor,
            target,
            preheat_headroom,
        )

        brake_should_hold = bridge_short_dip

        if brake_should_hold:
            # Keep the current factor flat during the short dip. Treating this
            # as a new brake request would incorrectly continue ramping upward.
            self._brake_last_t = now
            factor = self._brake_ramp
        else:
            factor = self._update_brake_ramp(
                False,
                now,
                ramp_in,
                ramp_out,
                hold_minutes=0.0,
            )

        # Hold and ramp-out still limit heating through the brake overlay.
        # Resume integration only once that overlay has fully released.
        pi_demand = self._pi_output(
            target, indoor, outdoor, now, cfg, freeze_integral=factor > 0.0
        )
        pi_fake = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, outdoor - pi_demand))

        # Fit the thermal model once after a completed brake phase has fully ramped out.
        if self._was_braking_last_cycle and factor <= 0.0:
            if self._thermal_model.should_refit():
                self._thermal_model.fit()
            self._was_braking_last_cycle = False

        if factor > 0.0:
            brake_temp = self._brake_temp(outdoor)
            fake_temp = pi_fake + (brake_temp - pi_fake) * factor
            fake_temp = max(MIN_FAKE_TEMP, min(MAX_FAKE_TEMP, fake_temp))
        else:
            fake_temp = pi_fake

        if holiday:
            mode = MODE_HOLIDAY
        elif brake_should_hold:
            mode = MODE_BRAKE_HOLD
        else:
            mode = MODE_PI
        await self._set_state(
            fake_temp,
            mode,
            {
                **self._base_attrs(
                    indoor,
                    target,
                    outdoor,
                    current_cat,
                    aggressiveness,
                    pi_demand,
                ),
                "price_offset_c": round(fake_temp - pi_fake, 2),
                "preheat_enabled": self._preheat_enabled(cfg),
                "brake_factor": round(factor, 3),
                "ramp_in_minutes": round(ramp_in, 1),
                "ramp_out_minutes": round(ramp_out, 1),
                "bridge_short_dip": bridge_short_dip,
                "brake_should_hold": brake_should_hold,
                "minutes_until_expensive": (
                    round(minutes_until_expensive, 0)
                    if minutes_until_expensive is not None
                    else None
                ),
                "bridge_limit_minutes": round(brake_hold, 1),
                "preheat_headroom_c": round(preheat_headroom, 2),
                "preheat_ceiling_c": round(preheat_ceiling, 2),
                "preheat_headroom_factor": round(headroom_factor, 3),
            },
            now,
        )

    def _send_savings_sample(
        self, now: datetime, offset_c: Any, cfg: Dict[str, Any]
    ) -> None:
        """Feed the observational savings estimate. Never affects control."""
        try:
            scale = price_scale_to_currency(self._current_price_unit)
            price = self._current_price
            reference = self._price_reference
            k = safe_float(cfg.get(SAVINGS_KWH_OPTION))
            async_dispatcher_send(
                self.hass,
                savings_signal(self._config_entry.entry_id),
                SavingsSample(
                    now=now,
                    offset_c=safe_float(offset_c) or 0.0,
                    price=price * scale if price is not None else None,
                    reference_price=(
                        reference * scale if reference is not None else None
                    ),
                    kwh_per_c_hour=k if k is not None else DEFAULT_KWH_PER_C_HOUR,
                ),
            )
        except Exception as err:
            _LOGGER.debug("Savings sample not sent: %s", err)

    @staticmethod
    def _build_price_plan(
        prices: List[float],
        categories: List[str],
        interval_minutes: int,
        current_slot: int,
        now: datetime,
        hours: int = 24,
    ) -> List[Dict[str, Any]]:
        """Upcoming price slots for display. Not used by control logic."""
        if not prices or len(categories) != len(prices):
            return []
        interval = max(1, interval_minutes)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = min(len(prices), current_slot + math.ceil(hours * 60 / interval))
        plan = []
        for i in range(max(0, current_slot), end):
            start = datetime.fromtimestamp(
                midnight.timestamp() + i * interval * 60, tz=timezone.utc
            )
            plan.append(
                {
                    "start": start.isoformat(),
                    "price": round(prices[i], 4),
                    "category": categories[i],
                }
            )
        return plan

    async def _get_prices(
        self,
        cfg: Dict[str, Any],
        now: datetime,
    ) -> Tuple[List[float], List[str], int, int]:
        self._current_price = None
        self._current_price_unit = None
        self._price_reference = None

        today_entity_id = cfg.get("electricity_price_entity")
        tomorrow_entity_id = cfg.get("price_tomorrow_entity") or today_entity_id

        if not today_entity_id:
            self._set_price_issue(
                "missing_today_entity",
                "PumpSteer price fetch failed: electricity_price_entity is not configured",
            )
            return [], [], 60, 0

        today_attr = get_attr(self.hass, today_entity_id, "today")
        today_raw_attr = get_attr(self.hass, today_entity_id, "raw_today")
        # Prefer a timestamped source when both numeric and detailed data exist.
        # A shortened numeric list can otherwise mimic a different valid interval.
        raw_today = self._prefer_timestamped_prices(today_attr, today_raw_attr)

        tomorrow_attr = get_attr(self.hass, tomorrow_entity_id, "tomorrow")
        tomorrow_raw_attr = get_attr(self.hass, tomorrow_entity_id, "raw_tomorrow")
        fallback_tomorrow_attr = get_attr(self.hass, today_entity_id, "tomorrow")
        fallback_tomorrow_raw_attr = get_attr(
            self.hass, today_entity_id, "raw_tomorrow"
        )
        if isinstance(tomorrow_attr, list) or isinstance(tomorrow_raw_attr, list):
            raw_tomorrow = self._prefer_timestamped_prices(
                tomorrow_attr, tomorrow_raw_attr
            )
        else:
            raw_tomorrow = self._prefer_timestamped_prices(
                fallback_tomorrow_attr, fallback_tomorrow_raw_attr
            )

        # Nord Pool sorts the repeated DST hour by local wall-clock time, which
        # interleaves +02:00 and +01:00 slots. Order by real (UTC) start so a
        # correct 25-hour day validates; gaps and duplicates are still rejected.
        raw_today = self._sort_by_utc_start(raw_today)
        raw_tomorrow = self._sort_by_utc_start(raw_tomorrow)

        prices_raw = [*raw_today, *raw_tomorrow]

        if not prices_raw:
            if (
                today_attr is None
                and today_raw_attr is None
                and tomorrow_attr is None
                and tomorrow_raw_attr is None
                and fallback_tomorrow_attr is None
                and fallback_tomorrow_raw_attr is None
            ):
                self._set_price_issue(
                    "missing_price_attributes",
                    (
                        "PumpSteer price fetch failed: no price list attributes found "
                        f"(today='{today_entity_id}', tomorrow='{tomorrow_entity_id}', "
                        "checked today/raw_today/tomorrow/raw_tomorrow)"
                    ),
                )
            else:
                unsupported_types = []
                for label, value in (
                    ("today", today_attr),
                    ("raw_today", today_raw_attr),
                    ("tomorrow", tomorrow_attr),
                    ("raw_tomorrow", tomorrow_raw_attr),
                    ("fallback_tomorrow", fallback_tomorrow_attr),
                    ("fallback_raw_tomorrow", fallback_tomorrow_raw_attr),
                ):
                    if value is not None and not isinstance(value, list):
                        unsupported_types.append(f"{label}={type(value).__name__}")
                self._set_price_issue(
                    "unsupported_price_format",
                    (
                        "PumpSteer price fetch failed: unsupported price sensor format "
                        f"(today='{today_entity_id}', tomorrow='{tomorrow_entity_id}', "
                        f"details={unsupported_types or ['no list entries']})"
                    ),
                )
            return [], [], 60, 0

        # A list position is a time slot. Dropping a malformed entry would
        # silently move every later price to an earlier time (or even day).
        interval_minutes = detect_price_interval_minutes(raw_today)
        today_prices = self._parse_price_day(raw_today)
        if (
            today_prices
            and self._has_slot_timestamps(raw_today)
            and self._has_slot_timestamps(raw_tomorrow)
            and not self._price_day_matches_slots(raw_today, now, interval_minutes)
        ):
            # Just after midnight the price sensor may still expose yesterday as
            # "today" while "tomorrow" already holds today's timestamped slots.
            # Use those slots instead of entering safe mode until it rolls over.
            rollover_interval = detect_price_interval_minutes(raw_tomorrow)
            rollover_prices = self._parse_price_day(raw_tomorrow)
            if rollover_prices and self._price_day_matches_slots(
                raw_tomorrow, now, rollover_interval
            ):
                _LOGGER.debug(
                    "Price sensor not rolled over yet; using its 'tomorrow' slots "
                    "as today (today='%s')",
                    today_entity_id,
                )
                raw_today, raw_tomorrow = raw_tomorrow, []
                interval_minutes = rollover_interval
                today_prices = rollover_prices
        if not today_prices or not self._price_day_matches_slots(
            raw_today, now, interval_minutes
        ):
            self._set_price_issue(
                "invalid_today_prices",
                (
                    "PumpSteer price parsing failed: today's price list has missing, "
                    f"invalid or misaligned slots (today='{today_entity_id}'); "
                    "cannot safely map prices to time slots"
                ),
            )
            return [], [], 60, 0

        tomorrow_prices = self._parse_price_day(raw_tomorrow)
        if tomorrow_prices and not self._price_day_matches_slots(
            raw_tomorrow, now + timedelta(days=1), interval_minutes
        ):
            tomorrow_prices = None
        if tomorrow_prices is None:
            self._set_price_issue(
                "invalid_tomorrow_prices",
                (
                    "PumpSteer ignoring tomorrow's price list because it has missing, "
                    f"invalid or misaligned slots (tomorrow='{tomorrow_entity_id}'); "
                    "using today's prices only"
                ),
            )
        else:
            self._clear_price_issue(today_entity_id, tomorrow_entity_id)

        prices = today_prices + (tomorrow_prices or [])
        self._price_reference = sum(today_prices) / len(today_prices)

        # Cache price thresholds once per calendar day per entity.
        # Recomputing hourly caused mid-slot reclassification: P80 could shift
        # just enough to flip an ongoing expensive slot to normal, releasing the
        # brake unexpectedly. Daily caching keeps thresholds stable throughout
        # the day; they refresh at midnight when new price data arrives.
        today_date = now.strftime("%Y-%m-%d")
        recalc_thresholds = (
            self._price_thresholds_cached_date is None
            or self._price_thresholds_entity_id != today_entity_id
            or self._price_thresholds_cached_date != today_date
        )

        if recalc_thresholds:
            midnight_grace = now.hour == 0 and now.minute < 15

            if today_prices and not midnight_grace:
                self._cached_p30, self._cached_p80 = await async_get_price_thresholds(
                    today_prices,
                )
                self._price_thresholds_cached_date = today_date
                self._price_thresholds_entity_id = today_entity_id

                _LOGGER.debug(
                    "Recomputed price thresholds: p30=%.3f p80=%.3f for entity %s (date=%s)",
                    self._cached_p30,
                    self._cached_p80,
                    today_entity_id,
                    today_date,
                )
                log_event(
                    "THRESHOLDS_SET",
                    p30=round(self._cached_p30, 4),
                    p80=round(self._cached_p80, 4),
                    date=today_date,
                )
            else:
                _LOGGER.debug(
                    "Price thresholds not cached yet (today_prices=%s, midnight_grace=%s), "
                    "keeping previous cached values: p30=%.3f p80=%.3f",
                    bool(today_prices),
                    midnight_grace,
                    self._cached_p30,
                    self._cached_p80,
                )
        self._p30 = self._cached_p30
        self._p80 = self._cached_p80

        if not math.isfinite(self._p30):
            self._p30 = 0.0
        if not math.isfinite(self._p80):
            self._p80 = 0.0

        categories = classify_price_list(prices, self._p30, self._p80)
        categories = filter_short_peaks(
            categories,
            interval_minutes,
            PEAK_FILTER_MIN_DURATION_MINUTES,
        )
        current_slot = compute_price_slot_index(now, interval_minutes, len(prices))

        # Capture the exact price value from the same parsed price snapshot and
        # slot index used for this control cycle's price classification. This
        # lets notifications and diagnostics report the price that actually
        # drove the mode decision, without re-reading a separate entity later.
        if 0 <= current_slot < len(prices):
            self._current_price = prices[current_slot]

        unit = get_attr(self.hass, today_entity_id, "unit_of_measurement")
        if isinstance(unit, str) and unit.strip():
            self._current_price_unit = unit.strip()

        return prices, categories, interval_minutes, current_slot

    @staticmethod
    def _sort_by_utc_start(items: List[Any]) -> List[Any]:
        """Sort fully timestamped, timezone-aware slots by their UTC start.

        Anything else is returned unchanged so the slot validator can reject it.
        Each price keeps its own timestamp, so sorting never moves a price
        to another slot.
        """
        keyed = []
        for item in items:
            if not isinstance(item, dict) or "start" not in item:
                return items
            try:
                start = datetime.fromisoformat(str(item["start"]))
            except (TypeError, ValueError):
                return items
            if start.utcoffset() is None:
                return items
            keyed.append((start.astimezone(timezone.utc), item))
        keyed.sort(key=lambda pair: pair[0])
        return [item for _, item in keyed]

    @staticmethod
    def _has_slot_timestamps(items: Any) -> bool:
        """True when every entry carries an explicit slot start time."""
        return (
            isinstance(items, list)
            and bool(items)
            and all(isinstance(item, dict) and "start" in item for item in items)
        )

    @staticmethod
    def _prefer_timestamped_prices(values: Any, detailed: Any) -> List[Any]:
        """Prefer explicit slot identity without rejecting numeric-only sensors."""
        if isinstance(detailed, list) and any(
            isinstance(item, dict) and ("start" in item or "end" in item)
            for item in detailed
        ):
            return detailed
        if isinstance(values, list):
            return values
        return detailed if isinstance(detailed, list) else []

    @staticmethod
    def _price_day_matches_slots(
        items: List[Any], day: datetime, interval_minutes: int
    ) -> bool:
        """Require a complete day and check explicit timestamps when supplied."""
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        if start.utcoffset() is not None:
            # Count elapsed slots, including 23/25-hour DST days.
            start = start.astimezone(timezone.utc)
            end = end.astimezone(timezone.utc)
        interval = timedelta(minutes=interval_minutes)
        if interval * len(items) != end - start:
            return False
        # Mixed timestamped and timestamp-free entries cannot be verified safely.
        has_timestamps = any(
            isinstance(item, dict) and ("start" in item or "end" in item)
            for item in items
        )
        for index, item in enumerate(items):
            if not has_timestamps:
                continue
            if not isinstance(item, dict) or "start" not in item or "end" not in item:
                return False
            try:
                slot_start = datetime.fromisoformat(str(item.get("start")))
                slot_end = datetime.fromisoformat(str(item.get("end")))
            except (TypeError, ValueError):
                return False
            if (
                slot_start != start + interval * index
                or slot_end != start + interval * (index + 1)
            ):
                return False
        return True

    @staticmethod
    def _parse_price_day(items: List[Any]) -> Optional[List[float]]:
        """Parse a day atomically so invalid slots cannot shift later prices."""
        prices: List[float] = []
        for item in items:
            value = PumpSteerSensor._extract_price(item)
            if value is None or not math.isfinite(value):
                return None
            prices.append(value)
        return prices

    @staticmethod
    def _extract_price(item: Any) -> Optional[float]:
        # bool is an int subclass, but never a valid electricity price.
        if item is None or isinstance(item, bool):
            return None

        if isinstance(item, dict):
            for key in ("value", "price"):
                if key in item:
                    return PumpSteerSensor._extract_price(item[key])
            return None

        if isinstance(item, (float, int)):
            return float(item)

        if isinstance(item, str):
            stripped = item.strip()
            if not stripped or stripped.lower() in ("unknown", "unavailable"):
                return None
            try:
                return float(stripped)
            except ValueError:
                return None

        return None

    async def _set_state(
        self,
        fake_temp: float,
        mode: str,
        extra: Dict[str, Any],
        now: datetime,
    ) -> None:
        # Close an active bridge when another control branch takes over before
        # the normal-control bridge block is reached.
        if self._bridge_short_dip_active and mode != MODE_BRAKE_HOLD:
            log_event(
                "BRIDGE_SHORT_DIP_END",
                brake_factor=round(self._brake_ramp, 3),
                new_mode=mode,
            )
            self._bridge_short_dip_active = False

        if self._safe_mode_warned and mode != MODE_SAFE:
            _LOGGER.info(
                "PumpSteer exited SAFE MODE and returned to normal control (mode=%s)",
                mode,
            )
            log_event("SAFE_MODE_EXIT", new_mode=mode)
            self._safe_mode_warned = False
        self._last_control_t = now
        self._controller_held = False
        self._state = round(fake_temp, 1)
        log_mode_change(
            old_mode=self._prev_mode,
            new_mode=mode,
            fake_temp=fake_temp,
            indoor=extra.get("indoor_temperature"),
            outdoor=extra.get("outdoor_temperature"),
            price_cat=extra.get("price_category"),
            p30=getattr(self, "_p30", None),
            p80=getattr(self, "_p80", None),
            brake_factor=extra.get("brake_factor"),
            ramp_in=extra.get("ramp_in_minutes"),
            comfort_floor=extra.get("comfort_floor_c"),
        )
        self._prev_mode = mode
        self._attributes = {
            "mode": mode,
            "fake_outdoor_temperature": self._state,
            "status": "ok",
            "last_updated": now.isoformat(),
            **extra,
            "price_reference": (
                round(self._price_reference, 4)
                if self._price_reference is not None
                else None
            ),
            "price_plan": self._price_plan,
        }

        cfg = self._cfg()
        self._send_savings_sample(now, extra.get("price_offset_c", 0.0), cfg)
        await self._push_validated_temperature(
            fake_temp,
            cfg,
            {
                key: extra.get(
                    attribute,
                    get_temperature(
                        self.hass, cfg.get(key), self._temperature_cutoff()
                    ),
                )
                for key, attribute in (
                    ("indoor_temp_entity", "indoor_temperature"),
                    ("real_outdoor_entity", "outdoor_temperature"),
                )
            },
        )

        if not self._thermal_learning_active:
            reason = self._thermal_learning_reason
            release = (
                (now, extra.get("indoor_temperature"))
                if reason == "comfort_floor"
                else None
            )
            self._report_shadow(reason, release=release)


class PumpSteerInputTemperatureSensor(SensorEntity):
    """Expose one qualified control input without reading its source again."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_native_unit_of_measurement = "°C"
    _attr_device_class = "temperature"
    _attr_state_class = "measurement"
    _attr_native_value = None
    _attr_extra_state_attributes: Optional[Dict[str, Any]] = None

    def __init__(self, controller: PumpSteerSensor, key: str) -> None:
        self._controller = controller
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{controller.unique_id}_{key}"
        self._attr_device_info = controller._attr_device_info

    @property
    def available(self) -> bool:
        return self._attr_native_value is not None

    @property
    def extra_state_attributes(self) -> Optional[Dict[str, Any]]:
        return self._attr_extra_state_attributes

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._controller._input_temperature_signal,
                self._async_update_from_controller,
            )
        )
        if not self._controller._update_in_progress:
            self._async_update_from_controller()

    @callback
    def _async_update_from_controller(self) -> None:
        value = self._controller._input_temperatures.get(self._key)
        attrs = self._controller._input_temperature_attributes.get(self._key)
        if (
            value != self._attr_native_value
            or attrs != self._attr_extra_state_attributes
        ):
            self._attr_native_value = value
            self._attr_extra_state_attributes = attrs
            self.async_write_ha_state()


class PumpSteerControllerStatusSensor(SensorEntity):
    """Expose controller mode even when the numeric output is unavailable."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "controller_status"
    _attr_native_value = "starting"
    _attr_icon = "mdi:shield-check-outline"
    _attr_extra_state_attributes = None

    def __init__(self, controller: PumpSteerSensor) -> None:
        self._controller = controller
        self._attr_unique_id = f"{controller.unique_id}_controller_status"
        self._attr_device_info = controller._attr_device_info
        self.entity_id = "sensor.pumpsteer_controller_status"

    @property
    def available(self) -> bool:
        return not self._controller._temperature_unloaded

    @property
    def extra_state_attributes(self):
        return self._attr_extra_state_attributes

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._controller._input_temperature_signal,
                self._async_update_from_controller,
            )
        )
        if not self._controller._update_in_progress:
            self._async_update_from_controller()

    @callback
    def _async_update_from_controller(self) -> None:
        source = self._controller.extra_state_attributes
        mode = source.get("mode") or "starting"
        attrs = {
            key: source[key]
            for key in (
                "status",
                "last_error",
                "receiver_state",
                "controller_state",
                "temperature_input_status",
                "outdoor_temperature",
            )
            if key in source
        }
        if (
            mode != self._attr_native_value
            or attrs != self._attr_extra_state_attributes
            or not self.available
        ):
            self._attr_native_value = mode
            self._attr_extra_state_attributes = attrs
            self.async_write_ha_state()


class ThermalOutlookSensor(SensorEntity):
    """Exposes ThermalOutlook as a HA sensor for visualization and debugging."""

    _attr_has_entity_name = True
    _attr_name = "Thermal Outlook"
    _attr_icon = "mdi:weather-partly-cloudy"
    _attr_should_poll = True

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry, weather_cache=None
    ) -> None:
        self._weather_cache = weather_cache
        self.hass = hass
        self._config_entry = config_entry
        self._attr_unique_id = f"{config_entry.entry_id}_thermal_outlook"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            name="PumpSteer",
            manufacturer="PumpSteer",
            model="Heat Pump Controller",
            sw_version=SW_VERSION,
        )
        from .forecast import ThermalOutlook

        self._outlook: Optional[ThermalOutlook] = ThermalOutlook(
            night_min_temp=None,
            day_max_temp=None,
            hours_below_threshold=0,
            effective_temp_now=None,
            warming_trend=False,
            cooling_trend=False,
            precool_risk=False,
            preheat_worthwhile=False,
            preheat_strength=0.0,
        )

    @property
    def state(self) -> str:
        if self._outlook is None:
            return "unavailable"
        if self._outlook.preheat_worthwhile:
            return "preheat"
        if self._outlook.precool_risk:
            return "precool"
        return "idle"

    @property
    def extra_state_attributes(self) -> dict:
        if self._outlook is None:
            return {}
        o = self._outlook
        return {
            "night_min_temp": o.night_min_temp,
            "day_max_temp": o.day_max_temp,
            "hours_below_threshold": o.hours_below_threshold,
            "effective_temp_now": (
                round(o.effective_temp_now, 1)
                if o.effective_temp_now is not None
                else None
            ),
            "warming_trend": o.warming_trend,
            "cooling_trend": o.cooling_trend,
            "precool_risk": o.precool_risk,
            "preheat_worthwhile": o.preheat_worthwhile,
            "preheat_strength": round(o.preheat_strength, 2),
            "expected_drop_c": o.expected_drop_c,
        }

    async def async_update(self) -> None:
        """Fetch forecast and compute ThermalOutlook."""
        from .forecast import async_build_forecast, analyze_thermal_outlook

        cfg = {**self._config_entry.data, **self._config_entry.options}
        weather_entity = cfg.get("weather_entity")
        price_entity = cfg.get("electricity_price_entity")
        summer_threshold = float(cfg.get("summer_threshold", DEFAULT_SUMMER_THRESHOLD))

        if not weather_entity or not price_entity:
            return
        try:
            points = await async_build_forecast(
                self.hass,
                price_entity_id=price_entity,
                weather_entity_id=weather_entity,
                horizon_hours=24,
                cache=self._weather_cache,
                diagnostic=True,
            )
            self._outlook = analyze_thermal_outlook(
                points,
                summer_threshold=summer_threshold,
                now_hour=dt_util.now().hour,
            )
        except Exception as err:
            _LOGGER.debug("ThermalOutlookSensor update failed: %s", err)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    from .pump_log import setup_pump_log

    await hass.async_add_executor_job(setup_pump_log)
    from .savings_sensor import PumpSteerSavingsSensor

    sensor = PumpSteerSensor(hass, config_entry)
    outlook_sensor = ThermalOutlookSensor(hass, config_entry, sensor._weather_cache)
    async_add_entities(
        [
            sensor,
            outlook_sensor,
            PumpSteerInputTemperatureSensor(sensor, "indoor_temperature"),
            PumpSteerInputTemperatureSensor(sensor, "outdoor_temperature"),
            # Created before the first control cycle can emit a sample.
            PumpSteerSavingsSensor(
                hass, config_entry.entry_id, sensor._attr_device_info
            ),
            PumpSteerControllerStatusSensor(sensor),
        ],
        update_before_add=False,
    )
    from . import _register_hot_water_platform

    _register_hot_water_platform(hass, config_entry, "sensor", async_add_entities)
