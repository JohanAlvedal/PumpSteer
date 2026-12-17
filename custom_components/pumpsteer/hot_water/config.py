"""Validate the optional hot water sensor selections."""

from __future__ import annotations

from typing import Any

from .const import (
    CONTROL_MODE,
    CONTROL_MODES,
    ENABLED,
    HYGIENE_ENTITY,
    PRODUCTION_ENTITY,
    TEMPERATURE_ENTITY,
)


def validate_hot_water_options(hass: Any, values: dict[str, Any]) -> dict[str, str]:
    """Keep disabled installations untouched and reject unsafe sensor choices."""
    if values.get(ENABLED) is not True:
        return {}
    errors: dict[str, str] = {}
    mode = values.get(CONTROL_MODE)
    if mode is not None and mode not in CONTROL_MODES:
        errors[CONTROL_MODE] = "invalid_control_mode"
    temperature_id = values.get(TEMPERATURE_ENTITY)
    if temperature_id:
        if not isinstance(temperature_id, str) or not temperature_id.startswith(
            "sensor."
        ):
            errors[TEMPERATURE_ENTITY] = "invalid_domain"
        elif (state := hass.states.get(temperature_id)) is None:
            errors[TEMPERATURE_ENTITY] = "entity_not_found"
        elif state.attributes.get("unit_of_measurement") != "°C":
            errors[TEMPERATURE_ENTITY] = "unsupported_unit"

    production_id = values.get(PRODUCTION_ENTITY)
    if production_id:
        if not isinstance(production_id, str) or production_id.split(".", 1)[0] not in {
            "binary_sensor",
            "switch",
            "sensor",
            "input_boolean",
        }:
            errors[PRODUCTION_ENTITY] = "invalid_domain"
        elif (state := hass.states.get(production_id)) is None:
            errors[PRODUCTION_ENTITY] = "entity_not_found"
        elif production_id.startswith("sensor.") and str(
            state.attributes.get("unit_of_measurement", "")
        ).strip().lower() not in {"w", "kw"}:
            errors[PRODUCTION_ENTITY] = "unsupported_unit"
        elif not production_id.startswith("sensor.") and state.attributes.get(
            "unit_of_measurement"
        ):
            errors[PRODUCTION_ENTITY] = "unsupported_unit"
    hygiene_id = values.get(HYGIENE_ENTITY)
    if hygiene_id:
        if not isinstance(hygiene_id, str) or hygiene_id.split(".", 1)[0] not in {
            "binary_sensor",
            "switch",
            "input_boolean",
        }:
            errors[HYGIENE_ENTITY] = "invalid_domain"
        elif hass.states.get(hygiene_id) is None:
            errors[HYGIENE_ENTITY] = "entity_not_found"
    return errors
