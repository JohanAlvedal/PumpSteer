"""Outdoor temperature selection.

Own sensors use a primary/backup pair with immediate failover and failback
hysteresis. Optionally the current temperature of the configured weather
entity can be used instead of, or weighted together with, the own sensors.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
from typing import Any

from homeassistant.util import dt as dt_util

from .utils import get_temperature, safe_float

OUTDOOR_PRIMARY_KEY = "real_outdoor_entity"
OUTDOOR_BACKUP_KEY = "outdoor_temp_entity_2"
OUTDOOR_KEYS = (OUTDOOR_PRIMARY_KEY, OUTDOOR_BACKUP_KEY)
FAILBACK_RECOVERY_CYCLES = 2

WEATHER_ENTITY_KEY = "weather_entity"
OUTDOOR_MODE_KEY = "outdoor_source_mode"
OUTDOOR_SENSOR_WEIGHT_KEY = "outdoor_sensor_weight"
OUTDOOR_WEATHER_WEIGHT_KEY = "outdoor_weather_weight"
OUTDOOR_MODE_SENSOR = "sensor"
OUTDOOR_MODE_WEATHER = "weather"
OUTDOOR_MODE_WEIGHTED = "weighted"
OUTDOOR_MODES = (OUTDOOR_MODE_SENSOR, OUTDOOR_MODE_WEATHER, OUTDOOR_MODE_WEIGHTED)
# Weather integrations poll periodically, so the report age reflects whether
# the provider is still reachable.
WEATHER_MAX_AGE = timedelta(hours=2)
WEATHER_TEMP_MIN_C = -50.0
WEATHER_TEMP_MAX_C = 50.0


@dataclass(frozen=True)
class OutdoorReading:
    """Selected outdoor temperature reading and backup state."""

    temperature: float | None
    active_entity: str | None
    using_backup: bool
    primary_entity: str | None
    backup_entity: str | None
    primary_recovery_count: int
    mode: str = OUTDOOR_MODE_SENSOR
    pair_active_entity: str | None = None
    pair_temperature: float | None = None
    weather_entity: str | None = None
    weather_temperature: float | None = None
    weather_active: bool = False
    weather_recovery_count: int = 0
    sensor_weight: float = 1.0
    weather_weight: float = 1.0

    @property
    def selected_sensor(self) -> str | None:
        """Own outdoor sensor currently selected by the primary/backup pair."""
        if self.mode == OUTDOOR_MODE_SENSOR:
            return self.active_entity
        return self.pair_active_entity

    @property
    def source_identity(self) -> tuple[str, ...]:
        """Sources contributing to this reading (empty when none)."""
        if self.mode == OUTDOOR_MODE_SENSOR:
            return (self.active_entity,) if self.active_entity else ()
        sources: list[str] = []
        use_pair = self.pair_temperature is not None and (
            self.mode == OUTDOOR_MODE_WEIGHTED or not self.weather_active
        )
        if use_pair and self.pair_active_entity:
            sources.append(self.pair_active_entity)
        if self.weather_active and self.weather_entity:
            sources.append(self.weather_entity)
        return tuple(sources)

    @property
    def effective_weights(self) -> dict[str, float]:
        """Effective share per contributing source (0..1)."""
        sources = self.source_identity
        if self.temperature is None or not sources:
            return {}
        if self.mode != OUTDOOR_MODE_WEIGHTED or len(sources) == 1:
            return {sources[0]: 1.0}
        total = self.sensor_weight + self.weather_weight
        return {
            sources[0]: round(self.sensor_weight / total, 4),
            sources[1]: round(self.weather_weight / total, 4),
        }

    @property
    def entity_attributes(self) -> dict[str, Any] | None:
        """Return metadata only when a backup sensor or weather is configured."""
        if self.mode != OUTDOOR_MODE_SENSOR:
            return {
                "outdoor_source_mode": self.mode,
                "primary_sensor": self.primary_entity,
                "backup_sensor": self.backup_entity,
                "active_sensor": self.pair_active_entity,
                "using_backup": self.using_backup,
                "weather_entity": self.weather_entity,
                "weather_active": self.weather_active,
                "active_sources": list(self.source_identity),
                "configured_weights": (
                    {"sensors": self.sensor_weight, "weather": self.weather_weight}
                    if self.mode == OUTDOOR_MODE_WEIGHTED
                    else None
                ),
                "effective_weights": self.effective_weights,
            }
        if not self.backup_entity:
            return None
        return {
            "primary_sensor": self.primary_entity,
            "backup_sensor": self.backup_entity,
            "active_sensor": self.active_entity,
            "using_backup": self.using_backup,
        }


def read_backup_temperature(
    hass: Any,
    entity_id: str | None,
    cutoff: datetime | None,
) -> float | None:
    """Read a backup outdoor sensor if its unit is Celsius or unset."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    unit = (getattr(state, "attributes", {}) or {}).get("unit_of_measurement")
    if unit not in (None, "°C"):
        return None
    return get_temperature(hass, entity_id, cutoff)


def outdoor_mode(cfg: dict[str, Any]) -> str:
    """Return the configured outdoor source mode; unknown or missing = sensor."""
    mode = cfg.get(OUTDOOR_MODE_KEY)
    return mode if mode in OUTDOOR_MODES else OUTDOOR_MODE_SENSOR


def outdoor_weights(cfg: dict[str, Any]) -> tuple[float, float]:
    """Return (own sensors, weather) weights; invalid values fall back to 1."""

    def weight(key: str) -> float:
        value = safe_float(cfg.get(key, 1.0))
        return float(value) if value is not None and value > 0 else 1.0

    return weight(OUTDOOR_SENSOR_WEIGHT_KEY), weight(OUTDOOR_WEATHER_WEIGHT_KEY)


def read_weather_temperature(
    hass: Any,
    entity_id: str | None,
    cutoff: datetime | None,
) -> float | None:
    """Read the current temperature of a weather entity in °C, or None.

    The value is rejected when the entity is missing, restored, unavailable,
    older than WEATHER_MAX_AGE, reported before the startup cutoff, in an
    unsupported unit or outside plausible outdoor bounds.
    """
    if not entity_id or not isinstance(entity_id, str):
        return None
    state = hass.states.get(entity_id)
    if state is None:
        return None
    attrs = getattr(state, "attributes", {}) or {}
    if attrs.get("restored") or state.state in ("unavailable", "unknown", "", None):
        return None
    reported = getattr(state, "last_reported", None) or getattr(
        state, "last_updated", None
    )
    if not isinstance(reported, datetime):
        return None
    try:
        now = dt_util.now()
        if reported > now or now - reported > WEATHER_MAX_AGE:
            return None
        if cutoff is not None and reported <= cutoff:
            return None
    except TypeError:
        return None
    temp = safe_float(attrs.get("temperature"))
    if temp is None:
        return None
    unit = attrs.get("temperature_unit")
    if unit in ("°F", "F"):
        temp = (temp - 32.0) * 5.0 / 9.0
    elif unit not in (None, "", "°C", "C"):
        return None
    if not isfinite(temp) or not WEATHER_TEMP_MIN_C <= temp <= WEATHER_TEMP_MAX_C:
        return None
    return temp


def combine_outdoor_temperature(
    mode: str,
    pair_temp: float | None,
    weather_temp: float | None,
    weather_active: bool,
    weights: tuple[float, float],
) -> float | None:
    """Combine own-sensor and weather temperatures according to the mode."""
    weather = weather_temp if weather_active else None
    if mode == OUTDOOR_MODE_WEATHER:
        return weather if weather is not None else pair_temp
    if mode == OUTDOOR_MODE_WEIGHTED:
        if pair_temp is not None and weather is not None:
            sensor_weight, weather_weight = weights
            total = sensor_weight + weather_weight
            value = (sensor_weight * pair_temp + weather_weight * weather) / total
            return value if isfinite(value) else None
        return pair_temp if pair_temp is not None else weather
    return pair_temp


def read_pair_temperature(
    hass: Any, cfg: dict[str, Any], active: str | None, cutoff: datetime | None
) -> float | None:
    """Re-read the currently selected own outdoor sensor."""
    if not active:
        return None
    if active == cfg.get(OUTDOOR_BACKUP_KEY):
        return read_backup_temperature(hass, active, cutoff)
    return get_temperature(hass, active, cutoff)


def read_outdoor_temperature(
    hass: Any,
    cfg: dict[str, Any],
    cutoff: datetime | None,
    *,
    previous_active: str | None = None,
    previous_primary: str | None = None,
    recovery_count: int = 0,
    previous_weather_active: bool | None = None,
    weather_recovery_count: int = 0,
) -> OutdoorReading:
    """Read outdoor temperature for the configured source mode.

    In sensor mode (the default) this is exactly the primary/backup selection.
    previous_active is the previously selected own sensor. Weather that drops
    out is used again only after FAILBACK_RECOVERY_CYCLES healthy reads.
    """
    pair = _read_sensor_pair(
        hass,
        cfg,
        cutoff,
        previous_active=previous_active,
        previous_primary=previous_primary,
        recovery_count=recovery_count,
    )
    mode = outdoor_mode(cfg)
    if mode == OUTDOOR_MODE_SENSOR:
        return pair

    raw_weather = cfg.get(WEATHER_ENTITY_KEY)
    weather_entity = (
        raw_weather if isinstance(raw_weather, str) and raw_weather else None
    )
    weather_temp = read_weather_temperature(hass, weather_entity, cutoff)
    weather_active = False
    next_recovery = 0
    if weather_temp is not None:
        if previous_weather_active is False and pair.temperature is not None:
            next_recovery = weather_recovery_count + 1
            weather_active = next_recovery >= FAILBACK_RECOVERY_CYCLES
            if weather_active:
                next_recovery = 0
        else:
            weather_active = True
    sensor_weight, weather_weight = outdoor_weights(cfg)
    temperature = combine_outdoor_temperature(
        mode,
        pair.temperature,
        weather_temp,
        weather_active,
        (sensor_weight, weather_weight),
    )
    if temperature is None:
        active = None
    elif weather_active and (mode == OUTDOOR_MODE_WEATHER or pair.temperature is None):
        active = weather_entity
    else:
        active = pair.active_entity
    return OutdoorReading(
        temperature=temperature,
        active_entity=active,
        using_backup=pair.using_backup,
        primary_entity=pair.primary_entity,
        backup_entity=pair.backup_entity,
        primary_recovery_count=pair.primary_recovery_count,
        mode=mode,
        pair_active_entity=pair.active_entity,
        pair_temperature=pair.temperature,
        weather_entity=weather_entity,
        weather_temperature=weather_temp,
        weather_active=weather_active,
        weather_recovery_count=next_recovery,
        sensor_weight=sensor_weight,
        weather_weight=weather_weight,
    )


def _read_sensor_pair(
    hass: Any,
    cfg: dict[str, Any],
    cutoff: datetime | None,
    *,
    previous_active: str | None = None,
    previous_primary: str | None = None,
    recovery_count: int = 0,
) -> OutdoorReading:
    """Read outdoor temperature with immediate failover and 2-cycle failback."""
    raw_primary = cfg.get(OUTDOOR_PRIMARY_KEY)
    primary = raw_primary if isinstance(raw_primary, str) and raw_primary else None
    raw_backup = cfg.get(OUTDOOR_BACKUP_KEY)
    backup = (
        raw_backup
        if isinstance(raw_backup, str) and raw_backup and raw_backup != primary
        else None
    )

    primary_temp = get_temperature(hass, primary, cutoff) if primary else None
    if not backup:
        return OutdoorReading(
            temperature=primary_temp,
            active_entity=primary if primary_temp is not None else None,
            using_backup=False,
            primary_entity=primary,
            backup_entity=None,
            primary_recovery_count=0,
        )

    backup_temp = read_backup_temperature(hass, backup, cutoff)
    if previous_active == backup and backup_temp is not None:
        if primary_temp is not None:
            effective_recovery = recovery_count if previous_primary == primary else 0
            next_recovery = effective_recovery + 1
            if next_recovery >= FAILBACK_RECOVERY_CYCLES:
                return OutdoorReading(
                    temperature=primary_temp,
                    active_entity=primary,
                    using_backup=False,
                    primary_entity=primary,
                    backup_entity=backup,
                    primary_recovery_count=0,
                )
            return OutdoorReading(
                temperature=backup_temp,
                active_entity=backup,
                using_backup=True,
                primary_entity=primary,
                backup_entity=backup,
                primary_recovery_count=next_recovery,
            )
        return OutdoorReading(
            temperature=backup_temp,
            active_entity=backup,
            using_backup=True,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )

    if primary_temp is not None:
        return OutdoorReading(
            temperature=primary_temp,
            active_entity=primary,
            using_backup=False,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )
    if backup_temp is not None:
        return OutdoorReading(
            temperature=backup_temp,
            active_entity=backup,
            using_backup=True,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )
    return OutdoorReading(
        temperature=None,
        active_entity=None,
        using_backup=False,
        primary_entity=primary,
        backup_entity=backup,
        primary_recovery_count=0,
    )
