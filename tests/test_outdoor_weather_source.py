"""Optional weather outdoor source: weather only and weighted combination."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_backup_outdoor_sensor import temperatures  # noqa: F401
from test_ohmigo_watchdog_safety import rig, update  # noqa: F401
from test_safe_mode_output import setup_sensor  # noqa: F401
from test_temperature_input_safety import _report, control  # noqa: F401

from custom_components.pumpsteer.options_flow import PumpSteerOptionsFlowHandler
from custom_components.pumpsteer.outdoor_temperature import (
    combine_outdoor_temperature,
    outdoor_mode,
    read_outdoor_temperature,
    read_weather_temperature,
)
from custom_components.pumpsteer.panel_options import DEFAULTS, validate_options
from custom_components.pumpsteer.sensor import MODE_PI, MODE_SAFE
from custom_components.pumpsteer.sensor_config import validate_sensor_fields

WEATHER = "weather.home"


def _weather(states, clock, temp=-1.0, **attrs):
    states[WEATHER] = SimpleNamespace(
        entity_id=WEATHER,
        state="cloudy",
        attributes={"temperature": temp, "temperature_unit": "°C", **attrs},
        last_reported=clock[0],
    )


def _mode(controller, mode, **extra):
    options = controller._config_entry.options
    options["weather_entity"] = WEATHER
    options["outdoor_source_mode"] = mode
    options.update(extra)


def test_missing_or_unknown_mode_is_sensor_mode():
    assert outdoor_mode({}) == "sensor"
    assert outdoor_mode({"outdoor_source_mode": "bogus"}) == "sensor"
    assert outdoor_mode({"outdoor_source_mode": "weighted"}) == "weighted"


def test_sensor_mode_ignores_weather_and_keeps_attributes(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=10.0)
    controller._config_entry.options["weather_entity"] = WEATHER
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3
    assert outdoor_entity.extra_state_attributes is None


def test_weather_only_uses_weather_temperature(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=-1.0)
    _mode(controller, "weather")
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_PI
    assert outdoor_entity.native_value == -1.0
    attrs = outdoor_entity.extra_state_attributes
    assert attrs["outdoor_source_mode"] == "weather"
    assert attrs["active_sources"] == [WEATHER]
    assert attrs["effective_weights"] == {WEATHER: 1.0}


def test_weather_only_falls_back_and_recovers_after_two_cycles(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=-1.0)
    _mode(controller, "weather")
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -1.0

    # Weather unavailable -> own sensor immediately.
    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    states[WEATHER].state = "unavailable"
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3

    # One healthy weather read is not enough to switch back.
    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    states[WEATHER].state = "cloudy"
    states[WEATHER].last_reported = clock[0]
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3

    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -1.0


def test_stale_weather_is_rejected(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=-1.0)
    states[WEATHER].last_reported = clock[0] - timedelta(hours=2, minutes=1)
    _mode(controller, "weather")
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3


def test_weather_only_without_any_source_enters_safe_mode(request):
    controller, states, clock, _, _ = request.getfixturevalue("temperatures")
    _weather(states, clock, temp=-1.0)
    states[WEATHER].state = "unavailable"
    _mode(controller, "weather", real_outdoor_entity="")
    asyncio.run(controller.async_update())
    attrs = controller.extra_state_attributes
    assert attrs["mode"] == MODE_SAFE
    assert WEATHER in attrs["status"]


def test_weather_only_without_own_sensor_runs_on_weather(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=2.5)
    _mode(controller, "weather", real_outdoor_entity="")
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_PI
    assert outdoor_entity.native_value == 2.5


def test_weighted_combines_and_redistributes(request):
    controller, states, clock, entities, _ = request.getfixturevalue("temperatures")
    _, outdoor_entity = entities
    _weather(states, clock, temp=0.7)
    _mode(
        controller,
        "weighted",
        outdoor_sensor_weight=1.0,
        outdoor_weather_weight=3.0,
    )
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == pytest.approx(0.25 * -3.3 + 0.75 * 0.7)
    attrs = outdoor_entity.extra_state_attributes
    assert attrs["effective_weights"] == {"sensor.outdoor": 0.25, WEATHER: 0.75}

    # Weather lost -> own sensor gets 100 %.
    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    states[WEATHER].state = "unavailable"
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3
    assert outdoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.outdoor": 1.0
    }


def test_weather_source_change_cancels_validation_session(request, monkeypatch):
    controller, states, clock, _, _ = request.getfixturevalue("temperatures")
    _weather(states, clock, temp=-1.0)
    _mode(controller, "weighted")
    asyncio.run(controller.async_update())
    interruptions = []
    monkeypatch.setattr(
        controller._thermal_model, "interrupt_shadow", interruptions.append
    )
    controller._thermal_model.start_validation_session(clock[0], 21.0, -2.0)

    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    states[WEATHER].state = "unavailable"
    asyncio.run(controller.async_update())
    assert controller._thermal_model.validation_session_active is False
    assert "outdoor_source_changed" in interruptions


def test_weather_temperature_units_bounds_and_restored(request):
    controller, states, clock = request.getfixturevalue("control")
    hass = controller.hass
    _weather(states, clock, temp=50.0, temperature_unit="°F")
    assert read_weather_temperature(hass, WEATHER, None) == pytest.approx(10.0)
    _weather(states, clock, temp=300.0, temperature_unit="K")
    assert read_weather_temperature(hass, WEATHER, None) is None
    _weather(states, clock, temp=60.0)
    assert read_weather_temperature(hass, WEATHER, None) is None
    _weather(states, clock, temp="n/a")
    assert read_weather_temperature(hass, WEATHER, None) is None
    _weather(states, clock, temp=1.0, restored=True)
    assert read_weather_temperature(hass, WEATHER, None) is None
    _weather(states, clock, temp=1.0)
    assert read_weather_temperature(hass, WEATHER, clock[0]) is None
    assert read_weather_temperature(hass, "weather.missing", None) is None


def test_combine_matches_modes():
    assert combine_outdoor_temperature("sensor", 1.0, 5.0, True, (1, 1)) == 1.0
    assert combine_outdoor_temperature("weather", 1.0, 5.0, True, (1, 1)) == 5.0
    assert combine_outdoor_temperature("weather", 1.0, 5.0, False, (1, 1)) == 1.0
    assert combine_outdoor_temperature("weighted", 1.0, 5.0, True, (1, 3)) == 4.0
    assert combine_outdoor_temperature("weighted", None, 5.0, True, (1, 3)) == 5.0
    assert combine_outdoor_temperature("weighted", None, None, True, (1, 3)) is None


def test_weather_without_fallback_activates_immediately_on_return(request):
    controller, states, clock = request.getfixturevalue("control")
    hass = controller.hass
    _weather(states, clock, temp=3.0)
    cfg = {"outdoor_source_mode": "weather", "weather_entity": WEATHER}
    reading = read_outdoor_temperature(hass, cfg, None, previous_weather_active=False)
    assert reading.temperature == 3.0
    assert reading.weather_active is True


def test_sensor_validation_by_mode(request):
    controller, states, _ = request.getfixturevalue("control")
    hass = controller.hass
    states[WEATHER] = SimpleNamespace(state="cloudy", attributes={"temperature": 1})
    base = {
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.indoor",
        "price_tomorrow_entity": "sensor.indoor",
        "weather_entity": "",
    }
    assert validate_sensor_fields(hass, base) == {}
    errors = validate_sensor_fields(hass, {**base, "outdoor_source_mode": "weather"})
    assert errors == {"weather_entity": "required_for_outdoor_mode"}
    errors = validate_sensor_fields(
        hass,
        {
            **base,
            "outdoor_source_mode": "weather",
            "weather_entity": WEATHER,
            "real_outdoor_entity": "",
        },
    )
    assert errors == {}
    errors = validate_sensor_fields(
        hass,
        {
            **base,
            "outdoor_source_mode": "weighted",
            "weather_entity": WEATHER,
            "real_outdoor_entity": "",
        },
    )
    assert errors == {"real_outdoor_entity": "required"}
    errors = validate_sensor_fields(hass, {**base, "outdoor_source_mode": "bogus"})
    assert errors == {"outdoor_source_mode": "invalid_outdoor_mode"}
    errors = validate_sensor_fields(
        hass,
        {
            **base,
            "outdoor_source_mode": "weather",
            "weather_entity": WEATHER,
            "real_outdoor_entity": "",
            "outdoor_temp_entity_2": "sensor.outdoor",
        },
    )
    assert errors == {"outdoor_temp_entity_2": "backup_requires_primary"}


def test_panel_options_defaults_and_weight_range(request):
    controller, states, _ = request.getfixturevalue("control")
    assert DEFAULTS["outdoor_source_mode"] == "sensor"
    assert DEFAULTS["outdoor_sensor_weight"] == 1.0
    assert DEFAULTS["outdoor_weather_weight"] == 1.0
    states["sensor.price"] = SimpleNamespace(
        state="1.0", attributes={"unit_of_measurement": "SEK/kWh"}
    )
    states[WEATHER] = SimpleNamespace(state="cloudy", attributes={"temperature": 1})
    values = {
        **DEFAULTS,
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.price",
        "price_tomorrow_entity": "sensor.price",
        "weather_entity": WEATHER,
        "outdoor_source_mode": "weighted",
        "outdoor_weather_weight": 0.0,
    }
    errors = validate_options(controller.hass, values)
    assert errors == {"outdoor_weather_weight": "invalid_weight"}
    assert (
        validate_options(controller.hass, {**values, "outdoor_weather_weight": 2.5})
        == {}
    )


def test_options_flow_keeps_mode_and_validates_weights(request):
    controller, states, _ = request.getfixturevalue("control")
    states["sensor.price_today"] = SimpleNamespace(state="1.0", attributes={})
    states["sensor.price_tomorrow"] = SimpleNamespace(state="1.0", attributes={})
    states[WEATHER] = SimpleNamespace(state="cloudy", attributes={"temperature": 1})
    flow = PumpSteerOptionsFlowHandler()
    flow.hass = controller.hass
    base_input = {
        "indoor_temp_entity": "sensor.indoor",
        "electricity_price_entity": "sensor.price_today",
        "price_tomorrow_entity": "sensor.price_tomorrow",
        "weather_entity": WEATHER,
        "outdoor_source_mode": "weather",
    }
    assert flow._validate_entities(base_input) == {}
    errors = flow._validate_entities({**base_input, "outdoor_source_mode": "sensor"})
    assert errors == {"real_outdoor_entity": "required"}
    errors = flow._validate_entities(
        {
            **base_input,
            "real_outdoor_entity": "sensor.outdoor",
            "outdoor_source_mode": "weighted",
            "outdoor_weather_weight": -1,
        }
    )
    assert errors == {"outdoor_weather_weight": "invalid_weight"}


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("sensor", {"sensor.indoor", "sensor.outdoor"}),
        ("weather", {"sensor.indoor", "sensor.outdoor", WEATHER}),
        ("weighted", {"sensor.indoor", "sensor.outdoor", WEATHER}),
    ],
)
def test_guard_watches_weather_outdoor_source(request, monkeypatch, mode, expected):
    from custom_components.pumpsteer import relay_guard

    sensor, _, _, manager, _ = request.getfixturevalue("rig")
    options = sensor._config_entry.options
    options["weather_entity"] = WEATHER
    options["outdoor_source_mode"] = mode
    watched = {}

    def subscribe(hass, entities, listener):
        watched.update(dict.fromkeys(entities, listener))
        return watched.clear

    monkeypatch.setattr(relay_guard, "async_track_state_change_event", subscribe)
    with manager.temperature_write(lambda: True, active_outdoor=None):
        assert set(watched) == expected


def test_config_flow_allows_weather_only_without_own_sensor(request):
    from custom_components.pumpsteer.config_flow import PumpSteerConfigFlow

    controller, states, _ = request.getfixturevalue("control")
    states["sensor.price"] = SimpleNamespace(state="1.0", attributes={})
    states[WEATHER] = SimpleNamespace(state="cloudy", attributes={"temperature": 1})
    flow = PumpSteerConfigFlow()
    flow.hass = controller.hass
    base = {
        "indoor_temp_entity": "sensor.indoor",
        "electricity_price_entity": "sensor.price",
        "price_tomorrow_entity": "sensor.price",
    }
    # Default mode keeps the existing requirement for an own outdoor sensor.
    assert flow._validate_entities(base) == {"real_outdoor_entity": "required"}
    assert flow._validate_entities({**base, "outdoor_source_mode": "weather"}) == {
        "weather_entity": "required_for_outdoor_mode"
    }
    weather_only = {**base, "outdoor_source_mode": "weather", "weather_entity": WEATHER}
    assert flow._validate_entities(weather_only) == {}
    assert flow._validate_entities(
        {**weather_only, "outdoor_source_mode": "weighted"}
    ) == {"real_outdoor_entity": "required"}


@pytest.mark.parametrize("lost", [WEATHER, "sensor.outdoor"])
def test_weighted_outdoor_source_loss_even_at_same_temperature(
    request, monkeypatch, lost
):
    controller, states, clock = request.getfixturevalue("control")
    _weather(states, clock, temp=-3.3)
    _mode(controller, "weighted", outdoor_sensor_weight=3.0, outdoor_weather_weight=1.0)

    async def forecast():
        states[lost].state = "unavailable"
        return []

    monkeypatch.setattr(controller, "_forecast_temps", forecast)
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_SAFE
    assert controller.state == -3.3
    assert [call[2]["value"] for call in controller.hass.services.calls] == [-3.3, -3.3]
    # The next cycle regulates normally using the still-valid source.
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_PI
    assert controller.extra_state_attributes["outdoor_temperature"] == -3.3


def test_weighted_weather_small_report_refreshes_control_input(request, monkeypatch):
    controller, states, clock = request.getfixturevalue("control")
    _weather(states, clock, temp=-3.3)
    _mode(controller, "weighted", outdoor_sensor_weight=3.0, outdoor_weather_weight=1.0)

    async def forecast():
        states[WEATHER].attributes["temperature"] = -3.1
        return []

    monkeypatch.setattr(controller, "_forecast_temps", forecast)
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_PI
    assert controller.extra_state_attributes["outdoor_temperature"] == pytest.approx(
        -3.25
    )
    assert len(controller.hass.services.calls) == 2
