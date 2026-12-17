"""Shared validation for PumpSteer's existing sensor configuration fields.

Both the Home Assistant options flow and the optional panel use this validation.
The control loop and the existing option storage are unchanged.
"""

from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from .outdoor_temperature import (
    OUTDOOR_MODE_KEY,
    OUTDOOR_MODE_SENSOR,
    OUTDOOR_MODE_WEATHER,
    OUTDOOR_MODES,
    read_backup_temperature,
)

SENSOR_FIELDS: tuple[str, ...] = (
    "indoor_temp_entity",
    "real_outdoor_entity",
    "electricity_price_entity",
    "price_tomorrow_entity",
    "weather_entity",
)

REQUIRED_SENSOR_FIELDS = frozenset(SENSOR_FIELDS[:-1])
TEMPERATURE_SENSOR_FIELDS = frozenset(("indoor_temp_entity", "real_outdoor_entity"))


def configured_sensor_fields(entry: Any) -> dict[str, str]:
    """Resolve the same data/options precedence used by PumpSteer's controller."""
    cfg = {**entry.data, **entry.options}
    return {field: cfg.get(field) or "" for field in SENSOR_FIELDS}


def validate_sensor_fields(hass: Any, values: dict[str, Any]) -> dict[str, str]:
    """Validate sensor selections without writing or touching controller state."""
    errors: dict[str, str] = {}
    raw_mode = values.get(OUTDOOR_MODE_KEY)
    mode = OUTDOOR_MODE_SENSOR if raw_mode in (None, "") else raw_mode
    if mode not in OUTDOOR_MODES:
        errors[OUTDOOR_MODE_KEY] = "invalid_outdoor_mode"
        mode = OUTDOOR_MODE_SENSOR
    for field in SENSOR_FIELDS:
        value = values.get(field)
        if not isinstance(value, str) or not value.strip():
            if field == "real_outdoor_entity" and mode == OUTDOOR_MODE_WEATHER:
                # Weather-only mode: own outdoor sensors are an optional fallback.
                continue
            if field == "weather_entity" and mode != OUTDOOR_MODE_SENSOR:
                errors[field] = "required_for_outdoor_mode"
            elif field in REQUIRED_SENSOR_FIELDS:
                errors[field] = "required"
            continue

        entity_id = value.strip()
        expected_domain = "weather" if field == "weather_entity" else "sensor"
        if not entity_id.startswith(f"{expected_domain}."):
            errors[field] = "invalid_domain"
            continue

        state = hass.states.get(entity_id)
        if state is None:
            errors[field] = "entity_not_found"
            continue

        if field in REQUIRED_SENSOR_FIELDS and state.state in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
            "",
            None,
        ):
            backup = values.get("outdoor_temp_entity_2")
            if not (
                field == "real_outdoor_entity"
                and isinstance(backup, str)
                and backup.startswith("sensor.")
                and backup != entity_id
                and read_backup_temperature(hass, backup, None) is not None
            ):
                errors[field] = "entity_unavailable"
                continue

        if field in TEMPERATURE_SENSOR_FIELDS:
            unit = state.attributes.get("unit_of_measurement")
            if unit in ("°F", "F", "°K", "K"):
                errors[field] = "unsupported_unit"

    backup = values.get("outdoor_temp_entity_2")
    if backup:
        key = "outdoor_temp_entity_2"
        if not values.get("real_outdoor_entity"):
            errors[key] = "backup_requires_primary"
        elif not isinstance(backup, str) or not backup.startswith("sensor."):
            errors[key] = "invalid_domain"
        elif backup == values.get("real_outdoor_entity"):
            errors[key] = "duplicate_outdoor_sensor"
        elif (state := hass.states.get(backup)) is None:
            errors[key] = "entity_not_found"
        elif state.attributes.get("unit_of_measurement") not in (None, "°C"):
            errors[key] = "unsupported_unit"

    return errors


def normalized_sensor_fields(values: dict[str, Any]) -> dict[str, str]:
    """Return only the five permitted sensor options, with no extra keys."""
    return {
        field: values[field].strip() if isinstance(values[field], str) else ""
        for field in SENSOR_FIELDS
    }
