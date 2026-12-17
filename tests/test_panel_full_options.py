"""Full panel settings must preserve controller options and reject unsafe selections."""

from types import SimpleNamespace

import pytest

from custom_components.pumpsteer.panel_options import (
    DEFAULTS,
    HOT_WATER_FIELDS,
    OPTION_FIELDS,
    configured_options,
    normalize_options,
    validate_options,
)


def _state(value, unit=None, device_class=None, **extra):
    attrs = {**extra}
    if unit is not None:
        attrs["unit_of_measurement"] = unit
    if device_class is not None:
        attrs["device_class"] = device_class
    return SimpleNamespace(state=value, attributes=attrs)


def _hass():
    states = {
        "sensor.indoor": _state("21", "°C", "temperature"),
        "sensor.indoor_2": _state("22", "°C", "temperature"),
        "sensor.indoor_f": _state("71.6", "°F", "temperature"),
        "sensor.outdoor": _state("-2", "°C", "temperature"),
        "sensor.price": _state("1.5", "SEK/kWh", today=[1, 2, 3], tomorrow=[2, 3]),
        "sensor.temperature_as_price": _state("21", "°C", "temperature"),
        "sensor.price_without_slots": _state("1.5", "SEK/kWh"),
        "sensor.unavailable_indoor": _state("unavailable", "°C", "temperature"),
        "weather.home": _state("sunny"),
        "number.ohmigo": _state("2.0", "°C"),
        "switch.relay": _state("off"),
    }
    return SimpleNamespace(states=SimpleNamespace(get=states.get))


def _valid():
    return {
        **DEFAULTS,
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.price",
        "price_tomorrow_entity": "sensor.price",
        "weather_entity": "weather.home",
    }


def test_full_panel_options_are_explicit_allowlist():
    # WaterSteer's six fields are saved by their own command.
    assert len(OPTION_FIELDS) == 25
    assert OPTION_FIELDS == tuple(DEFAULTS)
    assert not set(OPTION_FIELDS) & set(HOT_WATER_FIELDS)
    assert len(HOT_WATER_FIELDS) == 6
    assert validate_options(_hass(), _valid()) == {}


def test_options_override_data_without_copying_unrelated_fields():
    entry = SimpleNamespace(
        data={**_valid(), "future_backup_outdoor_sensor": "sensor.backup"},
        options={
            "indoor_temp_entity": "sensor.indoor_2",
            "ohmigo_entity": "number.ohmigo",
            "unknown_future_setting": "keep",
        },
    )
    resolved = configured_options(entry)
    assert resolved["indoor_temp_entity"] == "sensor.indoor_2"
    assert resolved["ohmigo_entity"] == "number.ohmigo"
    assert "future_backup_outdoor_sensor" not in resolved
    assert "unknown_future_setting" not in resolved


@pytest.mark.parametrize(
    ("key", "value", "error"),
    [
        ("indoor_temp_entity", "sensor.temperature_as_price", None),
        ("indoor_temp_entity", "sensor.price", "invalid_temperature_source"),
        ("real_outdoor_entity", "sensor.price", "invalid_temperature_source"),
        (
            "electricity_price_entity",
            "sensor.temperature_as_price",
            "invalid_price_source",
        ),
        ("ohmigo_entity", "sensor.indoor", "invalid_domain"),
        ("ohmigo_relay_entity", "number.ohmigo", "invalid_domain"),
        ("indoor_temp_entity_2", "sensor.price", "invalid_temperature_source"),
        ("indoor_temp_entity_2", "sensor.indoor", "duplicate_indoor_sensor"),
        ("indoor_temp_weight_1", "0", "invalid_weight"),
        ("indoor_temp_weight_2", "101", "invalid_weight"),
        ("ohmigo_interval_minutes", "61", "invalid_interval"),
        ("modbus_interval_minutes", "0", "invalid_interval"),
        ("savings_kwh_per_c_hour", "-0.1", "invalid_savings"),
        ("notification_level", "surprise", "invalid_notification_setting"),
        ("notification_cooldown_minutes", "45", "invalid_notification_setting"),
        ("modbus_service", "not a service", "invalid_service"),
    ],
)
def test_invalid_options_are_rejected(key, value, error):
    values = {**_valid(), key: value}
    result = validate_options(_hass(), values)
    if error is None:
        assert key not in result
    else:
        assert result[key] == error


def test_additional_fahrenheit_sensor_is_supported_by_weighted_model():
    values = {**_valid(), "indoor_temp_entity_2": "sensor.indoor_f"}
    assert validate_options(_hass(), values) == {}


def test_optional_temporarily_unavailable_indoor_sensor_is_allowed():
    values = {**_valid(), "indoor_temp_entity_2": "sensor.unavailable_indoor"}
    assert validate_options(_hass(), values) == {}


def test_known_price_source_without_tomorrow_slots_stays_selectable():
    values = {**_valid(), "price_tomorrow_entity": "sensor.price_without_slots"}
    assert validate_options(_hass(), values) == {}


def test_guard_interval_never_accepts_documented_watchdog_risk():
    values = {
        **_valid(),
        "ohmigo_relay_entity": "switch.relay",
        "ohmigo_interval_minutes": 15,
    }
    assert validate_options(_hass(), values)["ohmigo_interval_minutes"] == (
        "unsafe_guard_interval"
    )


def test_generic_service_requires_payload():
    values = {**_valid(), "modbus_service": "mqtt.publish"}
    assert validate_options(_hass(), values)["modbus_payload_template"] == (
        "required_payload"
    )


@pytest.mark.parametrize(
    ("key", "value", "error"),
    [
        ("indoor_temp_weight_1", float("nan"), "invalid_number"),
        ("indoor_temp_weight_1", True, "invalid_number"),
        ("savings_kwh_per_c_hour", "not a number", "invalid_number"),
        ("modbus_interval_minutes", "3.5", "invalid_interval"),
        ("ohmigo_interval_minutes", False, "invalid_interval"),
        ("show_panel", "true", "invalid_boolean"),
        ("indoor_temp_entity", 123, "invalid_format"),
    ],
)
def test_type_normalization_rejects_bad_values(key, value, error):
    _, errors = normalize_options({**_valid(), key: value})
    assert errors[key] == error


def test_exact_field_whitelist_rejects_unknown_key():
    _, errors = normalize_options({**_valid(), "future_sensor": "sensor.example"})
    assert errors["base"] == "invalid_fields"


def test_types_are_normalized_without_changing_other_fields():
    values = {
        **_valid(),
        "indoor_temp_weight_2": "2.5",
        "ohmigo_interval_minutes": "5",
        "modbus_interval_minutes": "10",
        "savings_kwh_per_c_hour": "0.07",
        "show_panel": True,
    }
    normalized, errors = normalize_options(values)
    assert errors == {}
    assert normalized["indoor_temp_weight_2"] == 2.5
    assert normalized["ohmigo_interval_minutes"] == 5
    assert normalized["modbus_interval_minutes"] == 10
    assert normalized["savings_kwh_per_c_hour"] == 0.07
    assert normalized["show_panel"] is True


def test_legacy_integer_notification_cooldown_remains_editable():
    values = {**_valid(), "notification_cooldown_minutes": 60}
    normalized, errors = normalize_options(values)
    assert errors == {}
    assert normalized["notification_cooldown_minutes"] == "60"


def test_backup_outdoor_with_weighted_indoor():
    values = {
        **_valid(),
        "indoor_temp_entity_2": "sensor.indoor_2",
        "outdoor_temp_entity_2": "sensor.indoor",
    }
    assert validate_options(_hass(), values) == {}
    for source, error in [
        ("sensor.outdoor", "duplicate_outdoor_sensor"),
        ("sensor.indoor_f", "unsupported_unit"),
        ("sensor.price", "unsupported_unit"),
    ]:
        values["outdoor_temp_entity_2"] = source
        assert validate_options(_hass(), values) == {"outdoor_temp_entity_2": error}


@pytest.mark.parametrize("outage", ["unknown", "unavailable"])
def test_backup_can_cover_outdoor_outage_in_both_editors(outage):
    from custom_components.pumpsteer.options_flow import PumpSteerOptionsFlowHandler

    hass = _hass()
    flow = PumpSteerOptionsFlowHandler()
    flow.hass = hass
    primary = hass.states.get("sensor.outdoor")
    primary.state = outage
    primary.attributes = {}
    values = _valid()
    backup = hass.states.get("sensor.indoor_2")
    for validate in (flow._validate_entities, lambda v: validate_options(hass, v)):
        assert validate(values)["real_outdoor_entity"] == "entity_unavailable"
        configured = {**values, "outdoor_temp_entity_2": "sensor.indoor_2"}
        assert validate(configured) == {}
        for invalid in ("unknown", "unavailable", "nan", "bad"):
            backup.state = invalid
            assert validate(configured)["real_outdoor_entity"] == "entity_unavailable"
        backup.state = "0"
        backup.attributes["restored"] = True
        assert validate(configured)["real_outdoor_entity"] == "entity_unavailable"
        backup.attributes.pop("restored")
        assert validate(configured) == {}
        for invalid in ("sensor.indoor_f", "sensor.missing", "sensor.outdoor"):
            assert (
                validate({**configured, "outdoor_temp_entity_2": invalid})[
                    "real_outdoor_entity"
                ]
                == "entity_unavailable"
            )
        assert (
            validate({**configured, "real_outdoor_entity": "sensor.missing"})[
                "real_outdoor_entity"
            ]
            == "entity_not_found"
        )
