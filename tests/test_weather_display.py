"""Weather observations never qualify as control inputs."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_safe_mode_output import setup_sensor  # noqa: F401

from custom_components.pumpsteer.weather_display import PumpSteerWeatherDisplaySensor


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("valid", 5.0),
        ("fahrenheit", 5.0),
        ("missing", None),
        ("invalid", None),
        ("unit", None),
        ("old", None),
        ("unknown", None),
        ("restored", None),
        ("no_timestamp", None),
        ("future", None),
    ],
)
def test_weather_display_never_dispatches(case, expected, request):
    controller, states, clock = request.getfixturevalue("setup_sensor")
    del controller._config_entry.options["real_outdoor_entity"]
    controller._config_entry.data["display_weather_entity"] = "weather.home"
    weather = SimpleNamespace(
        entity_id="weather.home",
        state="cloudy" if case != "unknown" else "unavailable",
        last_reported=clock[0],
        attributes={
            "temperature": {"fahrenheit": 41, "invalid": "nan"}.get(case, 5),
            "temperature_unit": {"fahrenheit": "°F", "unit": "kelvin"}.get(case, "°C"),
            "apparent_temperature": 11,
            "forecast": [{"temperature": 42}],
            "restored": case == "restored",
        },
    )
    if case == "old":
        weather.last_reported -= timedelta(hours=2)
    if case == "future":
        weather.last_reported += timedelta(hours=2)
    if case == "no_timestamp":
        del weather.last_reported
    if case == "missing":
        del weather.attributes["temperature"]
    states["weather.home"] = weather

    display = PumpSteerWeatherDisplaySensor("weather.home", controller)
    display.hass = controller.hass
    asyncio.run(display.async_update())
    asyncio.run(controller.async_update())
    assert display._attr_native_value == expected
    assert display._attr_available == (expected is not None)
    assert display._attr_extra_state_attributes["source_entity"] == "weather.home"
    assert controller.state is None
    assert controller.hass.services.calls == []
    states.pop("weather.home")
    asyncio.run(display.async_update())
    assert display._attr_native_value is None
    assert not display._attr_available
