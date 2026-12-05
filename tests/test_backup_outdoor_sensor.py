"""Offline regressions for optional backup outdoor temperature sensor."""

import asyncio
from datetime import timedelta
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


def test_single_outdoor_sensor_preserves_behavior(temperatures):
    controller, _, clock, entities, writes = temperatures
    indoor_entity, outdoor_entity = entities
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3
    assert outdoor_entity.extra_state_attributes is None
    assert indoor_entity.extra_state_attributes is None
    assert writes[1] == [-3.3]

    clock[0] += timedelta(minutes=1)
    asyncio.run(controller.async_update())
    assert writes[1] == [-3.3]


def test_backup_outdoor_failover_and_two_cycle_failback_hysteresis(temperatures):
    controller, states, clock, entities, _ = temperatures
    _, outdoor_entity = entities
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="-5.5",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]

    # Primary active initially.
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3
    assert outdoor_entity.extra_state_attributes == {
        "primary_sensor": "sensor.outdoor",
        "backup_sensor": "sensor.outdoor_backup",
        "active_sensor": "sensor.outdoor",
        "using_backup": False,
    }

    # Primary unavailable -> immediate failover to backup.
    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_PI
    assert outdoor_entity.native_value == -5.5
    assert outdoor_entity.extra_state_attributes["active_sensor"] == (
        "sensor.outdoor_backup"
    )
    assert outdoor_entity.extra_state_attributes["using_backup"] is True

    # 1 good primary cycle -> stays on backup (hysteresis).
    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "-3.3"
    states["sensor.outdoor"].last_reported = clock[0]
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -5.5
    assert outdoor_entity.extra_state_attributes["using_backup"] is True

    # Primary drops again -> recovery counter resets.
    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -5.5
    assert controller._outdoor_primary_recovery == 0

    # 1st good cycle -> still on backup.
    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "-3.3"
    states["sensor.outdoor"].last_reported = clock[0]
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -5.5
    assert outdoor_entity.extra_state_attributes["using_backup"] is True

    # 2nd consecutive good cycle -> fails back to primary.
    clock[0] += timedelta(minutes=1)
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == -3.3
    assert outdoor_entity.extra_state_attributes["active_sensor"] == "sensor.outdoor"
    assert outdoor_entity.extra_state_attributes["using_backup"] is False


@pytest.mark.parametrize("unit,accepted", [("°C", True), (None, True), ("°F", False)])
def test_backup_outdoor_unit_validation(temperatures, unit, accepted):
    controller, states, clock, entities, _ = temperatures
    _, outdoor_entity = entities
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor"].state = "unavailable"
    attrs = {"unit_of_measurement": unit} if unit is not None else {}
    states["sensor.outdoor_backup"] = SimpleNamespace(state="-4.0", attributes=attrs)
    states["sensor.outdoor_backup"].last_reported = clock[0]

    asyncio.run(controller.async_update())
    if accepted:
        assert controller.extra_state_attributes["mode"] == MODE_PI
        assert outdoor_entity.native_value == -4.0
        assert outdoor_entity.extra_state_attributes["using_backup"] is True
    else:
        assert controller.extra_state_attributes["mode"] == MODE_SAFE
        assert outdoor_entity.available is False
        assert outdoor_entity.extra_state_attributes["active_sensor"] is None


def test_total_outdoor_dropout_enters_safe_mode(temperatures):
    controller, states, clock, entities, _ = temperatures
    _, outdoor_entity = entities
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor"].state = "unavailable"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="unavailable",
        attributes={"unit_of_measurement": "°C"},
    )
    asyncio.run(controller.async_update())
    assert controller.extra_state_attributes["mode"] == MODE_SAFE
    assert "sensor.outdoor" in controller.extra_state_attributes["status"]
    assert "sensor.outdoor_backup" in controller.extra_state_attributes["status"]
    assert outdoor_entity.available is False
    assert outdoor_entity.extra_state_attributes["active_sensor"] is None
    assert outdoor_entity.extra_state_attributes["using_backup"] is False


def test_identical_outdoor_readings_publish_switch_without_churn(temperatures):
    controller, states, clock, entities, writes = temperatures
    _, outdoor_entity = entities
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor"].state = "0"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="0",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]

    asyncio.run(controller.async_update())
    assert len(writes[1]) == 1

    # Failover keeps 0.0 C, but active_sensor/using_backup changes -> publishes once.
    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert outdoor_entity.native_value == 0.0
    assert outdoor_entity.extra_state_attributes["using_backup"] is True
    assert len(writes[1]) == 2

    # Unchanged cycle must not emit redundant state writes.
    clock[0] += timedelta(minutes=1)
    asyncio.run(controller.async_update())
    assert len(writes[1]) == 2


def test_outdoor_source_switch_cancels_thermal_validation(temperatures):
    controller, states, clock, _, _ = temperatures
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="-3.3",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]
    asyncio.run(controller.async_update())

    controller._thermal_model.start_validation_session(clock[0], 21.0, -3.3)
    assert controller._thermal_model.validation_session_active is True

    clock[0] += timedelta(minutes=1)
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(controller.async_update())
    assert controller._thermal_model.validation_session_active is False


def test_options_flow_validates_backup_outdoor_sensor(request):
    controller, states, _ = request.getfixturevalue("control")
    states["sensor.price_today"] = SimpleNamespace(state="1.0", attributes={})
    states["sensor.price_tomorrow"] = SimpleNamespace(state="1.0", attributes={})
    states["sensor.outdoor_backup"] = SimpleNamespace(state="-4.0", attributes={})

    flow = PumpSteerOptionsFlowHandler()
    flow.hass = controller.hass
    base_input = {
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.price_today",
        "price_tomorrow_entity": "sensor.price_tomorrow",
    }

    errors = flow._validate_entities(
        {**base_input, "outdoor_temp_entity_2": "sensor.missing"}
    )
    assert errors == {"outdoor_temp_entity_2": "entity_not_found"}

    errors = flow._validate_entities(
        {**base_input, "outdoor_temp_entity_2": "sensor.outdoor"}
    )
    assert errors == {"outdoor_temp_entity_2": "duplicate_outdoor_sensor"}

    errors = flow._validate_entities(
        {**base_input, "outdoor_temp_entity_2": "sensor.outdoor_backup"}
    )
    assert errors == {}


def test_mid_write_failover_between_gos_and_ohmigo_blocks_second_write(temperatures):
    controller, states, clock, entities, _ = temperatures
    _, outdoor_entity = entities
    controller._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor"].state = "-3.3"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="-3.3",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]

    calls = controller.hass.services.calls

    async def dispatch(domain, service, data, blocking=False):
        calls.append((domain, service, data))
        states["sensor.outdoor"].state = "unavailable"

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
    assert outdoor_entity.extra_state_attributes is None


def test_mid_write_backup_failover_blocks_relay_active_and_recovers(
    request, monkeypatch
):
    sensor, states, clock, manager, receiver = request.getfixturevalue("rig")
    outdoor_entity = sensor_module.PumpSteerInputTemperatureSensor(
        sensor, "outdoor_temperature"
    )
    outdoor_entity.hass = sensor.hass
    outdoor_entity.async_write_ha_state = lambda: None
    asyncio.run(outdoor_entity.async_added_to_hass())

    sensor._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor"].state = "-3.3"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="-3.3",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]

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
            states["sensor.outdoor"].state = "unavailable"
            for callback in list(listeners):
                callback(SimpleNamespace(data={"entity_id": "sensor.outdoor"}))
            await asyncio.sleep(0)

    async def scenario():
        sensor.hass.services.async_call = dispatch
        await update(sensor, manager)
        assert subscribed
        assert "sensor.outdoor_backup" in subscribed[0]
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
        assert outdoor_entity.native_value == -3.3
        assert outdoor_entity.extra_state_attributes["active_sensor"] == (
            "sensor.outdoor_backup"
        )
        assert outdoor_entity.extra_state_attributes["using_backup"] is True

    asyncio.run(scenario())


def test_backup_flap_during_number_await_blocks_relay_active(request, monkeypatch):
    sensor, states, clock, manager, receiver = request.getfixturevalue("rig")
    sensor._config_entry.options["outdoor_temp_entity_2"] = "sensor.outdoor_backup"
    states["sensor.outdoor_backup"] = SimpleNamespace(
        state="-3.3",
        attributes={"unit_of_measurement": "°C"},
    )
    _report(states, clock)
    states["sensor.outdoor_backup"].last_reported = clock[0]

    listeners = []
    original = sensor.hass.services.async_call

    def subscribe(hass, entities, listener):
        listeners.append(listener)
        return lambda: listeners.remove(listener)

    monkeypatch.setattr(relay_guard, "async_track_state_change_event", subscribe)

    async def dispatch(domain, service, data, blocking=False):
        await original(domain, service, data, blocking)
        if domain == "number":
            states["sensor.outdoor_backup"].state = "unavailable"
            for callback in list(listeners):
                callback(SimpleNamespace(data={"entity_id": "sensor.outdoor_backup"}))
            states["sensor.outdoor_backup"].state = "-3.3"
            states["sensor.outdoor_backup"].last_reported = clock[0]
            await asyncio.sleep(0)

    sensor.hass.services.async_call = dispatch
    asyncio.run(update(sensor, manager))
    assert not receiver.active
    assert all(call[0] == "number" for call in receiver.calls)
    assert listeners == []
