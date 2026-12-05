"""Offline regressions for weighted indoor sensors and weight attributes."""

import asyncio
import json
import os
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_ohmigo_watchdog_safety import rig, update  # noqa: F401
from test_safe_mode_output import setup_sensor  # noqa: F401
from test_temperature_input_safety import _report, control  # noqa: F401

from custom_components.pumpsteer import relay_guard
from custom_components.pumpsteer import sensor as sensor_module
from custom_components.pumpsteer.options_flow import PumpSteerOptionsFlowHandler
from custom_components.pumpsteer.sensor import MODE_PI, MODE_SAFE


@pytest.fixture
def temperatures(request):
    controller, states, clock = request.getfixturevalue("control")
    entities = [
        sensor_module.PumpSteerInputTemperatureSensor(controller, key)
        for key in ("indoor_temperature", "outdoor_temperature")
    ]
    writes = [[], []]
    for index, entity in enumerate(entities):
        entity.hass = controller.hass
        entity.async_write_ha_state = lambda i=index, e=entity: writes[i].append(
            e.native_value
        )
        asyncio.run(entity.async_added_to_hass())
    return controller, states, clock, entities, writes


def test_single_indoor_sensor_preserves_behavior_and_exposes_weights(temperatures):
    controller, _, _, entities, _ = temperatures
    indoor_entity, outdoor_entity = entities
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == 21.0
    assert indoor_entity.extra_state_attributes == {
        "configured_sensors": ["sensor.indoor"],
        "active_sensors": ["sensor.indoor"],
        "configured_weights": {"sensor.indoor": 1.0},
        "effective_weights": {"sensor.indoor": 1.0},
        "sensors": [
            {
                "entity_id": "sensor.indoor",
                "configured_weight": 1.0,
                "effective_weight": 1.0,
                "active": True,
            }
        ],
    }
    assert outdoor_entity.extra_state_attributes is None


def test_weighted_indoor_sensors_reweight_on_dropout_and_recover(temperatures):
    controller, states, clock, entities, _ = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_entity_3="sensor.room3",
        indoor_temp_weight_1=5,
        indoor_temp_weight_2=3,
        indoor_temp_weight_3=2,
    )
    states["sensor.indoor"].state = "20"
    states["sensor.room2"] = SimpleNamespace(state="22", attributes={})
    states["sensor.room3"] = SimpleNamespace(state="24", attributes={})
    _report(states, clock)
    for name in ("sensor.room2", "sensor.room3"):
        states[name].last_reported = clock[0]

    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == pytest.approx(21.4)
    attrs = indoor_entity.extra_state_attributes
    assert attrs["effective_weights"] == {
        "sensor.indoor": 0.5,
        "sensor.room2": 0.3,
        "sensor.room3": 0.2,
    }
    serialized = json.dumps(attrs)
    assert '"20"' not in serialized
    assert "22" not in serialized
    assert "24" not in serialized

    # Drop middle sensor: effective weights normalize over remaining sensors (5/7, 2/7).
    clock[0] += timedelta(minutes=1)
    states["sensor.room2"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == pytest.approx(148 / 7)
    attrs = indoor_entity.extra_state_attributes
    assert attrs["active_sensors"] == ["sensor.indoor", "sensor.room3"]
    assert attrs["configured_weights"] == {
        "sensor.indoor": 5.0,
        "sensor.room2": 3.0,
        "sensor.room3": 2.0,
    }
    assert attrs["effective_weights"] == {
        "sensor.indoor": 0.7143,
        "sensor.room2": 0.0,
        "sensor.room3": 0.2857,
    }
    assert [row["active"] for row in attrs["sensors"]] == [True, False, True]

    # Recovery restores original weights.
    clock[0] += timedelta(minutes=1)
    states["sensor.room2"].state = "22"
    states["sensor.room2"].last_reported = clock[0]
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == pytest.approx(21.4)
    assert indoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.indoor": 0.5,
        "sensor.room2": 0.3,
        "sensor.room3": 0.2,
    }

    # Total dropout enters safe mode and sets effective weights to 0.0.
    clock[0] += timedelta(minutes=1)
    states["sensor.indoor"].state = "unavailable"
    states["sensor.room2"].state = "unavailable"
    states["sensor.room3"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_SAFE
    assert indoor_entity.available is False
    assert indoor_entity.extra_state_attributes["active_sensors"] == []
    assert indoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.indoor": 0.0,
        "sensor.room2": 0.0,
        "sensor.room3": 0.0,
    }


def test_identical_readings_publish_weight_change_without_churn(temperatures):
    controller, states, clock, entities, writes = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=3,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "21"
    states["sensor.room2"] = SimpleNamespace(state="21", attributes={})
    _report(states, clock)
    states["sensor.room2"].last_reported = clock[0]

    asyncio.run(controller.async_update())
    assert len(writes[0]) == 1

    # Dropout keeps 21.0 °C, but effective weights change from 0.75/0.25 to 1.0/0.0.
    clock[0] += timedelta(minutes=1)
    states["sensor.room2"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == 21.0
    assert indoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.indoor": 1.0,
        "sensor.room2": 0.0,
    }
    assert len(writes[0]) == 2

    # Unchanged cycle must not emit redundant state writes.
    clock[0] += timedelta(minutes=1)
    _report(states, clock)
    asyncio.run(controller.async_update())
    assert len(writes[0]) == 2


def test_source_mix_change_cancels_thermal_validation_and_clears_on_error(
    temperatures, monkeypatch
):
    controller, states, clock, entities, _ = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=1,
        indoor_temp_weight_2=1,
    )
    states["sensor.room2"] = SimpleNamespace(state="21", attributes={})
    _report(states, clock)
    states["sensor.room2"].last_reported = clock[0]
    asyncio.run(controller.async_update())

    controller._thermal_model.start_validation_session(clock[0], 21.0, -3.3)
    assert controller._thermal_model.validation_session_active is True

    clock[0] += timedelta(minutes=1)
    states["sensor.room2"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert controller._thermal_model.validation_session_active is False

    async def failure():
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(controller, "_forecast_temps", failure)
    asyncio.run(controller.async_update())
    assert indoor_entity.extra_state_attributes is None


def test_options_flow_validates_additional_indoor_sensors_and_weights(request):
    controller, states, _ = request.getfixturevalue("control")
    states["sensor.price_today"] = SimpleNamespace(state="1.0", attributes={})
    states["sensor.price_tomorrow"] = SimpleNamespace(state="1.0", attributes={})
    states["sensor.room2"] = SimpleNamespace(state="21.0", attributes={})

    flow = PumpSteerOptionsFlowHandler()
    flow.hass = controller.hass
    base_input = {
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.price_today",
        "price_tomorrow_entity": "sensor.price_tomorrow",
    }

    errors = flow._validate_entities(
        {**base_input, "indoor_temp_entity_2": "sensor.missing"}
    )
    assert errors == {"indoor_temp_entity_2": "entity_not_found"}

    errors = flow._validate_entities(
        {**base_input, "indoor_temp_entity_2": "sensor.indoor"}
    )
    assert errors == {"indoor_temp_entity_2": "duplicate_indoor_sensor"}

    errors = flow._validate_entities({**base_input, "indoor_temp_weight_2": 0})
    assert errors == {"indoor_temp_weight_2": "invalid_weight"}

    errors = flow._validate_entities(
        {
            **base_input,
            "indoor_temp_weight_1": 3,
            "indoor_temp_entity_2": "sensor.room2",
            "indoor_temp_weight_2": 1.5,
        }
    )
    assert errors == {}


@pytest.mark.parametrize("kind", ["dropout", "recovery"])
def test_mid_write_indoor_mix_change_between_gos_and_ohmigo_blocks_second_write(
    temperatures, kind
):
    controller, states, clock, entities, _ = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=3,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "21"
    states["sensor.room2"] = SimpleNamespace(
        state="21" if kind == "dropout" else "unavailable",
        attributes={},
    )
    _report(states, clock)
    states["sensor.room2"].last_reported = clock[0]

    calls = controller.hass.services.calls

    async def dispatch(domain, service, data, blocking=False):
        calls.append((domain, service, data))
        if kind == "dropout":
            states["sensor.room2"].state = "unavailable"
        else:
            clock[0] += timedelta(seconds=1)
            states["sensor.room2"].state = "21"
            states["sensor.room2"].last_reported = clock[0]

    controller.hass.services.async_call = dispatch
    asyncio.run(controller.async_update())
    assert len(calls) == 1
    assert calls[0][0] == "test_output"
    assert controller._ohmigo_last_push is None
    assert controller.state is None
    assert controller.extra_state_attributes["mode"] == MODE_SAFE
    assert (
        controller.extra_state_attributes["temperature_input_status"] == "interrupted"
    )
    assert indoor_entity.extra_state_attributes is None


@pytest.mark.parametrize("kind", ["dropout", "recovery"])
def test_mid_write_indoor_mix_change_blocks_relay_active_and_recovers(
    request, monkeypatch, kind
):
    sensor, states, clock, manager, receiver = request.getfixturevalue("rig")
    indoor_entity = sensor_module.PumpSteerInputTemperatureSensor(
        sensor, "indoor_temperature"
    )
    indoor_entity.hass = sensor.hass
    indoor_entity.async_write_ha_state = lambda: None
    asyncio.run(indoor_entity.async_added_to_hass())

    sensor._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=3,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "21"
    states["sensor.room2"] = SimpleNamespace(
        state="21" if kind == "dropout" else "unavailable",
        attributes={},
    )
    _report(states, clock)
    states["sensor.room2"].last_reported = clock[0]

    subscribed = []
    listeners = []
    original = sensor.hass.services.async_call

    def subscribe(hass, entities, listener):
        subscribed.append(list(entities))
        listeners.append(listener)
        return lambda: listeners.remove(listener)

    monkeypatch.setattr(relay_guard, "async_track_state_change_event", subscribe)

    async def dispatch(domain, service, data, blocking=False):
        await original(domain, service, data, blocking)
        if domain == "number":
            if kind == "dropout":
                states["sensor.room2"].state = "unavailable"
            else:
                clock[0] += timedelta(seconds=1)
                states["sensor.room2"].state = "21"
                states["sensor.room2"].last_reported = clock[0]
            for callback in list(listeners):
                callback(SimpleNamespace(data={"entity_id": "sensor.room2"}))
            await asyncio.sleep(0)

    async def scenario():
        sensor.hass.services.async_call = dispatch
        await update(sensor, manager)
        assert subscribed
        assert "sensor.room2" in subscribed[0]
        assert not receiver.active
        assert all(call[0] == "number" for call in receiver.calls)
        assert sensor.state is None
        assert sensor.extra_state_attributes["mode"] == MODE_SAFE
        assert (
            sensor.extra_state_attributes["temperature_input_status"] == "interrupted"
        )
        assert listeners == []

        sensor.hass.services.async_call = original
        clock[0] += timedelta(minutes=5)
        await update(sensor, manager)
        assert sensor.extra_state_attributes["mode"] == MODE_PI
        assert receiver.active
        assert indoor_entity.native_value == 21.0
        expected_weights = (
            {"sensor.indoor": 1.0, "sensor.room2": 0.0}
            if kind == "dropout"
            else {"sensor.indoor": 0.75, "sensor.room2": 0.25}
        )
        assert indoor_entity.extra_state_attributes["effective_weights"] == (
            expected_weights
        )

    asyncio.run(scenario())


def test_secondary_indoor_flap_during_number_await_blocks_relay_active(
    request, monkeypatch
):
    sensor, states, clock, manager, receiver = request.getfixturevalue("rig")
    sensor._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=3,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "21"
    states["sensor.room2"] = SimpleNamespace(state="21", attributes={})
    _report(states, clock)
    states["sensor.room2"].last_reported = clock[0]

    listeners = []
    original = sensor.hass.services.async_call

    def subscribe(hass, entities, listener):
        listeners.append(listener)
        return lambda: listeners.remove(listener)

    monkeypatch.setattr(relay_guard, "async_track_state_change_event", subscribe)

    async def dispatch(domain, service, data, blocking=False):
        await original(domain, service, data, blocking)
        if domain == "number":
            states["sensor.room2"].state = "unavailable"
            for callback in list(listeners):
                callback(SimpleNamespace(data={"entity_id": "sensor.room2"}))
            states["sensor.room2"].state = "21"
            states["sensor.room2"].last_reported = clock[0]
            await asyncio.sleep(0)

    sensor.hass.services.async_call = dispatch
    asyncio.run(update(sensor, manager))
    assert not receiver.active
    assert all(call[0] == "number" for call in receiver.calls)
    assert listeners == []


def test_panel_weighted_indoor_rendering():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            raise AssertionError("Node.js must be installed in CI")
        pytest.skip("Node.js not available")
    script = Path(__file__).resolve().parent / "panel_render_check.mjs"
    result = subprocess.run(
        [node, str(script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_weighted_indoor_normalizes_fahrenheit_and_kelvin_to_celsius(temperatures):
    controller, states, clock, entities, _ = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=1,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "20"
    states["sensor.indoor"].attributes = {"unit_of_measurement": "°C"}
    states["sensor.room2"] = SimpleNamespace(
        state="68",
        attributes={"unit_of_measurement": "°F"},
        last_reported=clock[0],
    )
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == pytest.approx(20.0)
    assert indoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.indoor": 0.5,
        "sensor.room2": 0.5,
    }

    clock[0] += timedelta(minutes=1)
    controller._config_entry.options.update(
        indoor_temp_entity_3="sensor.room3",
        indoor_temp_weight_3=1,
    )
    states["sensor.room3"] = SimpleNamespace(
        state="299.15",
        attributes={"unit_of_measurement": "K"},
        last_reported=clock[0],
    )
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == pytest.approx(22.0)


def test_weighted_indoor_rejects_incompatible_unit(temperatures):
    controller, states, clock, entities, _ = temperatures
    indoor_entity, _ = entities
    controller._config_entry.options.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=1,
        indoor_temp_weight_2=1,
    )
    states["sensor.indoor"].state = "20"
    states["sensor.indoor"].attributes = {"unit_of_measurement": "°C"}
    states["sensor.room2"] = SimpleNamespace(
        state="50",
        attributes={"unit_of_measurement": "%"},
        last_reported=clock[0],
    )
    asyncio.run(controller.async_update())
    assert indoor_entity.native_value == 20.0
    assert indoor_entity.extra_state_attributes["active_sensors"] == ["sensor.indoor"]
    assert indoor_entity.extra_state_attributes["effective_weights"] == {
        "sensor.indoor": 1.0,
        "sensor.room2": 0.0,
    }

    clock[0] += timedelta(minutes=1)
    states["sensor.indoor"].attributes = {"unit_of_measurement": "%"}
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_SAFE
    assert indoor_entity.available is False
