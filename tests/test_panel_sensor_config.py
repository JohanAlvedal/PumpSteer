"""Sensor-panel configuration must preserve existing options and input validation."""

from types import SimpleNamespace

import pytest

from custom_components.pumpsteer.sensor_config import (
    SENSOR_FIELDS,
    configured_sensor_fields,
    normalized_sensor_fields,
    validate_sensor_fields,
)

VALUES = {
    "indoor_temp_entity": "sensor.indoor",
    "real_outdoor_entity": "sensor.outdoor",
    "electricity_price_entity": "sensor.price",
    "price_tomorrow_entity": "sensor.price",
    "weather_entity": "weather.home",
}


def _hass():
    def state(value, unit=None):
        attrs = {} if unit is None else {"unit_of_measurement": unit}
        return SimpleNamespace(state=value, attributes=attrs)

    states = {
        "sensor.indoor": state("21.0", "°C"),
        "sensor.outdoor": state("-2.0", "°C"),
        "sensor.price": state("1.0", "SEK/kWh"),
        "sensor.fahrenheit": state("70", "°F"),
        "sensor.unavailable": state("unavailable", "°C"),
        "weather.home": state("sunny"),
    }
    return SimpleNamespace(states=SimpleNamespace(get=states.get))


def test_sensor_fields_match_existing_flow_options():
    assert len(SENSOR_FIELDS) == 5
    assert validate_sensor_fields(_hass(), VALUES) == {}


def test_sensor_fields_follow_options_precedence_without_other_options():
    entry = SimpleNamespace(
        data={**VALUES, "notify_service": "notify.home"},
        options={
            "indoor_temp_entity": "sensor.new_indoor",
            "ohmigo_entity": "number.gos",
        },
    )
    values = configured_sensor_fields(entry)
    assert values["indoor_temp_entity"] == "sensor.new_indoor"
    assert values["weather_entity"] == "weather.home"
    assert "ohmigo_entity" not in values
    assert "notify_service" not in values


@pytest.mark.parametrize(
    ("key", "value", "code"),
    [
        ("indoor_temp_entity", "", "required"),
        ("real_outdoor_entity", "sensor.missing", "entity_not_found"),
        ("indoor_temp_entity", "sensor.unavailable", "entity_unavailable"),
        ("indoor_temp_entity", "sensor.fahrenheit", "unsupported_unit"),
        ("indoor_temp_entity", "weather.home", "invalid_domain"),
        ("weather_entity", "sensor.indoor", "invalid_domain"),
        ("price_tomorrow_entity", "weather.home", "invalid_domain"),
    ],
)
def test_invalid_sensor_fields_rejected(key, value, code):
    incoming = {**VALUES, key: value}
    assert validate_sensor_fields(_hass(), incoming)[key] == code


def test_optional_weather_can_be_unset():
    values = {**VALUES, "weather_entity": ""}
    assert validate_sensor_fields(_hass(), values) == {}


def test_normalized_values_do_not_copy_unrelated_options():
    values = {**VALUES, "notify_service": "notify.home"}
    assert normalized_sensor_fields(values) == VALUES

