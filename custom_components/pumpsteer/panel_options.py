"""Typed, allowlisted panel access to PumpSteer's existing integration options.

This module does not change control decisions or write any settings files.
The native Home Assistant options flow remains available.
"""

from __future__ import annotations

import math
from typing import Any

from .const import (
    NOTIFICATION_COOLDOWN_CHOICES,
    NOTIFICATION_COOLDOWN_OPTION,
    NOTIFICATION_LEVEL_OPTION,
    NOTIFICATION_LEVELS,
    OHMIGO_RELAY_ENTITY,
    SAVINGS_KWH_OPTION,
    SHOW_PANEL_OPTION,
)
from .savings import (
    DEFAULT_KWH_PER_C_HOUR,
    MAX_KWH_PER_C_HOUR,
    MIN_KWH_PER_C_HOUR,
)
from .outdoor_temperature import (
    OUTDOOR_MODE_KEY,
    OUTDOOR_MODE_SENSOR,
    OUTDOOR_SENSOR_WEIGHT_KEY,
    OUTDOOR_WEATHER_WEIGHT_KEY,
)
from .sensor_config import SENSOR_FIELDS, validate_sensor_fields
from .hot_water.config import validate_hot_water_options
from .hot_water.const import (
    CONTROL_BLOCK_ONLY,
    CONTROL_MODE,
    ENABLED,
    HYGIENE_ENTITY,
    PRODUCTION_CHANGE_DRIVEN,
    PRODUCTION_ENTITY,
    TEMPERATURE_ENTITY,
)

DEFAULTS: dict[str, Any] = {
    "indoor_temp_entity": "",
    "indoor_temp_entity_2": "",
    "indoor_temp_entity_3": "",
    "indoor_temp_weight_1": 1.0,
    "indoor_temp_weight_2": 1.0,
    "indoor_temp_weight_3": 1.0,
    "real_outdoor_entity": "",
    "outdoor_temp_entity_2": "",
    OUTDOOR_MODE_KEY: OUTDOOR_MODE_SENSOR,
    OUTDOOR_SENSOR_WEIGHT_KEY: 1.0,
    OUTDOOR_WEATHER_WEIGHT_KEY: 1.0,
    "electricity_price_entity": "",
    "price_tomorrow_entity": "",
    "weather_entity": "",
    "notify_service": "",
    NOTIFICATION_LEVEL_OPTION: "all",
    NOTIFICATION_COOLDOWN_OPTION: "0",
    "ohmigo_entity": "",
    OHMIGO_RELAY_ENTITY: "",
    "ohmigo_interval_minutes": 5,
    "modbus_service": "",
    "modbus_payload_template": "",
    "modbus_interval_minutes": 5,
    SAVINGS_KWH_OPTION: DEFAULT_KWH_PER_C_HOUR,
    SHOW_PANEL_OPTION: False,
}

# WaterSteer has its own panel form and save command, so a PumpSteer save and
# a WaterSteer save never send, compare or write each other's fields.
HOT_WATER_DEFAULTS: dict[str, Any] = {
    ENABLED: False,
    CONTROL_MODE: CONTROL_BLOCK_ONLY,
    TEMPERATURE_ENTITY: "",
    PRODUCTION_ENTITY: "",
    PRODUCTION_CHANGE_DRIVEN: False,
    HYGIENE_ENTITY: "",
}

OPTION_FIELDS = tuple(DEFAULTS)
OPTION_FIELD_SET = frozenset(OPTION_FIELDS)
HOT_WATER_FIELDS = tuple(HOT_WATER_DEFAULTS)
HOT_WATER_FIELD_SET = frozenset(HOT_WATER_FIELDS)
TEXT_FIELDS = frozenset(
    (
        *SENSOR_FIELDS,
        "outdoor_temp_entity_2",
        OUTDOOR_MODE_KEY,
        "indoor_temp_entity_2",
        "indoor_temp_entity_3",
        "notify_service",
        NOTIFICATION_LEVEL_OPTION,
        NOTIFICATION_COOLDOWN_OPTION,
        "ohmigo_entity",
        OHMIGO_RELAY_ENTITY,
        "modbus_service",
        "modbus_payload_template",
        TEMPERATURE_ENTITY,
        PRODUCTION_ENTITY,
        HYGIENE_ENTITY,
        CONTROL_MODE,
    )
)
BOOLEAN_FIELDS = frozenset((SHOW_PANEL_OPTION, ENABLED, PRODUCTION_CHANGE_DRIVEN))
FLOAT_FIELDS = frozenset(
    (
        "indoor_temp_weight_1",
        "indoor_temp_weight_2",
        "indoor_temp_weight_3",
        OUTDOOR_SENSOR_WEIGHT_KEY,
        OUTDOOR_WEATHER_WEIGHT_KEY,
        SAVINGS_KWH_OPTION,
    )
)
INTERVAL_FIELDS = frozenset(("ohmigo_interval_minutes", "modbus_interval_minutes"))
EXTRA_INDOOR_FIELDS = ("indoor_temp_entity_2", "indoor_temp_entity_3")
TEMPERATURE_FIELDS = frozenset(
    ("indoor_temp_entity", "real_outdoor_entity", *EXTRA_INDOOR_FIELDS)
)
PRICE_FIELDS = frozenset(("electricity_price_entity", "price_tomorrow_entity"))


def _resolved(entry: Any, defaults: dict[str, Any]) -> dict[str, Any]:
    current = {**entry.data, **entry.options}
    return {
        key: current.get(key) if current.get(key) is not None else default
        for key, default in defaults.items()
    }


def configured_options(entry: Any) -> dict[str, Any]:
    """Get PumpSteer options with controller-equivalent option-over-data precedence."""
    return _resolved(entry, DEFAULTS)


def configured_hot_water_options(entry: Any) -> dict[str, Any]:
    """Get the WaterSteer options with the same precedence and defaults."""
    return _resolved(entry, HOT_WATER_DEFAULTS)


def normalize_options(
    values: dict[str, Any], fields: tuple[str, ...] = OPTION_FIELDS
) -> tuple[dict[str, Any], dict[str, str]]:
    """Convert form values to persisted native types and reject malformed input."""
    result: dict[str, Any] = {}
    errors: dict[str, str] = {}
    if set(values) != set(fields):
        return {}, {"base": "invalid_fields"}
    for key in fields:
        value = values[key]
        if key in TEXT_FIELDS:
            # Older installs may store notification cooldown as an integer.
            if key == NOTIFICATION_COOLDOWN_OPTION and type(value) is int:
                value = str(value)
            if not isinstance(value, str):
                errors[key] = "invalid_format"
                continue
            result[key] = value.strip()
        elif key in FLOAT_FIELDS:
            if isinstance(value, bool):
                errors[key] = "invalid_number"
                continue
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                errors[key] = "invalid_number"
                continue
            if not math.isfinite(number):
                errors[key] = "invalid_number"
                continue
            result[key] = number
        elif key in INTERVAL_FIELDS:
            if isinstance(value, bool):
                errors[key] = "invalid_interval"
                continue
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                errors[key] = "invalid_interval"
                continue
            if not math.isfinite(number) or not number.is_integer():
                errors[key] = "invalid_interval"
                continue
            result[key] = int(number)
        elif key in BOOLEAN_FIELDS:
            if not isinstance(value, bool):
                errors[key] = "invalid_boolean"
                continue
            result[key] = value
    return result, errors


def normalize_hot_water_options(
    values: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Normalize exactly the WaterSteer panel fields."""
    return normalize_options(values, HOT_WATER_FIELDS)


def validate_hot_water_panel_options(
    hass: Any, values: dict[str, Any]
) -> dict[str, str]:
    """Validate the WaterSteer form with the same rules as the options dialog."""
    normalized, errors = normalize_hot_water_options(values)
    if errors:
        return errors
    return validate_hot_water_options(hass, normalized)


def _is_temp_source(state: Any, *, allow_other_units: bool) -> bool:
    """Check that the entity represents temperature rather than arbitrary data."""
    attrs = state.attributes or {}
    unit = attrs.get("unit_of_measurement")
    if unit in ("°F", "F", "K", "°K"):
        return allow_other_units
    if unit not in ("°C", "C", None, ""):
        return False
    if attrs.get("device_class") == "temperature":
        return True
    if unit in ("°C", "C"):
        return True
    try:
        return math.isfinite(float(state.state))
    except (ValueError, TypeError, OverflowError):
        return False


def _is_price_source(state: Any) -> bool:
    """Recognize sensors exposing actual price information."""
    attrs = state.attributes or {}
    if any(
        isinstance(attrs.get(k), (list, tuple))
        for k in ("today", "raw_today", "tomorrow", "raw_tomorrow")
    ):
        return True
    unit = str(attrs.get("unit_of_measurement") or "").lower()
    return "/kwh" in unit or "/mwh" in unit


def validate_options(hass: Any, values: dict[str, Any]) -> dict[str, str]:
    """Validate all writable panel fields before changing any config entry."""
    normalized, errors = normalize_options(values)
    if errors:
        return errors

    errors.update(validate_sensor_fields(hass, normalized))
    for key in TEMPERATURE_FIELDS.intersection(SENSOR_FIELDS):
        if key in errors:
            continue
        state = hass.states.get(normalized[key])
        # A primary outage can leave no metadata to classify until it returns.
        if (
            key == "real_outdoor_entity"
            and state is not None
            and state.state in ("unknown", "unavailable", "", None)
            and not state.attributes.get("unit_of_measurement")
            and not state.attributes.get("device_class")
        ):
            continue
        if state is not None and not _is_temp_source(state, allow_other_units=False):
            errors[key] = "invalid_temperature_source"

    seen_indoor = {normalized["indoor_temp_entity"]}
    for key in EXTRA_INDOOR_FIELDS:
        entity_id = normalized[key]
        if not entity_id:
            continue
        if not entity_id.startswith("sensor."):
            errors[key] = "invalid_domain"
            continue
        if entity_id in seen_indoor:
            errors[key] = "duplicate_indoor_sensor"
            continue
        seen_indoor.add(entity_id)
        state = hass.states.get(entity_id)
        if state is None:
            errors[key] = "entity_not_found"
        elif state.state not in (
            "unavailable",
            "unknown",
            "",
            None,
        ) and not _is_temp_source(state, allow_other_units=True):
            errors[key] = "invalid_temperature_source"

    for key in PRICE_FIELDS:
        if key in errors:
            continue
        state = hass.states.get(normalized[key])
        if state is not None and not _is_price_source(state):
            errors[key] = "invalid_price_source"

    for key, domain in (("ohmigo_entity", "number"), (OHMIGO_RELAY_ENTITY, "switch")):
        entity_id = normalized[key]
        if not entity_id:
            continue
        if not entity_id.startswith(domain + "."):
            errors[key] = "invalid_domain"
        elif hass.states.get(entity_id) is None:
            errors[key] = "entity_not_found"

    for key in (
        "indoor_temp_weight_1",
        "indoor_temp_weight_2",
        "indoor_temp_weight_3",
        OUTDOOR_SENSOR_WEIGHT_KEY,
        OUTDOOR_WEATHER_WEIGHT_KEY,
    ):
        if not 0.1 <= normalized[key] <= 100:
            errors[key] = "invalid_weight"

    for key in INTERVAL_FIELDS:
        if not 1 <= normalized[key] <= 60:
            errors[key] = "invalid_interval"

    if normalized[OHMIGO_RELAY_ENTITY] and normalized["ohmigo_interval_minutes"] >= 15:
        errors["ohmigo_interval_minutes"] = "unsafe_guard_interval"

    if not MIN_KWH_PER_C_HOUR <= normalized[SAVINGS_KWH_OPTION] <= MAX_KWH_PER_C_HOUR:
        errors[SAVINGS_KWH_OPTION] = "invalid_savings"

    if normalized[NOTIFICATION_LEVEL_OPTION] not in NOTIFICATION_LEVELS:
        errors[NOTIFICATION_LEVEL_OPTION] = "invalid_notification_setting"

    if normalized[NOTIFICATION_COOLDOWN_OPTION] not in {
        str(n) for n in NOTIFICATION_COOLDOWN_CHOICES
    }:
        errors[NOTIFICATION_COOLDOWN_OPTION] = "invalid_notification_setting"

    service = normalized["modbus_service"]
    if service and (
        service.count(".") != 1
        or any(not part.replace("_", "").isalnum() for part in service.split("."))
        or any(not part for part in service.split("."))
    ):
        errors["modbus_service"] = "invalid_service"
    if service and not normalized["modbus_payload_template"]:
        errors["modbus_payload_template"] = "required_payload"

    # The native options flow also accepts bare notify service names.
    notify = normalized["notify_service"]
    if notify and (" " in notify or notify.startswith(".") or notify.endswith(".")):
        errors["notify_service"] = "invalid_service"
    return errors
