"""Offline temperature qualification and dispatch interruption regressions."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_safe_mode_output import setup_sensor  # noqa: F401 -- shared HA boundary

from custom_components.pumpsteer.sensor import MODE_PI, MODE_SAFE
from custom_components.pumpsteer.settings import STARTUP_REPORT_GRACE_MINUTES


@pytest.fixture
def control(request, monkeypatch):
    sensor, states, clock = request.getfixturevalue("setup_sensor")
    sensor._config_entry.options["aggressiveness"] = 0

    async def prices(cfg, now):
        return [1.0] * 24, ["normal"] * 24, 60, 0

    async def forecast():
        return []

    monkeypatch.setattr(sensor, "_get_prices", prices)
    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    sensor.async_write_ha_state = lambda: None
    return sensor, states, clock


def _report(states, clock, **attributes):
    for key in ("sensor.indoor", "sensor.outdoor"):
        states[key].attributes = dict(attributes)
        states[key].last_reported = clock[0]


def test_explicit_restored_numeric_not_used(control):
    sensor, states, clock = control
    _report(states, clock, restored=True)
    asyncio.run(sensor.async_update())
    assert sensor.state is None
    assert sensor.hass.services.calls == []


@pytest.mark.parametrize("metadata", ["missing", "old", "naive"])
def test_unqualified_report_rejected_after_start(control, metadata):
    sensor, states, clock = control
    asyncio.run(sensor._handle_ha_started(None))
    clock[0] += timedelta(seconds=1)
    for key in ("sensor.indoor", "sensor.outdoor"):
        if metadata == "old":
            states[key].last_reported = clock[0] - timedelta(days=1)
        elif metadata == "naive":
            states[key].last_reported = clock[0].replace(tzinfo=None)
    asyncio.run(sensor.async_update())
    assert sensor.state is None
    assert sensor.hass.services.calls == []


def test_restore_pulse_unavailable_then_unchanged_fresh_report(control):
    sensor, states, clock = control
    _report(states, clock, restored=True)
    asyncio.run(sensor._handle_ha_started(None))
    clock[0] += timedelta(seconds=1)
    _report(states, clock, restored=True)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    states["sensor.outdoor"].state = "-3.3"
    clock[0] += timedelta(seconds=1)
    _report(states, clock)
    for key in ("sensor.indoor", "sensor.outdoor"):
        states[key].last_changed = clock[0] - timedelta(days=1)
        states[key].last_updated = states[key].last_changed
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    clock[0] += _grace()
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2


@pytest.mark.parametrize("fresh_metadata", [False, True])
def test_start_waits_then_accepts_live_reports(control, fresh_metadata):
    sensor, states, clock = control
    _report(states, clock)
    asyncio.run(sensor._handle_ha_started(None))
    assert sensor.hass.services.calls == []
    clock[0] += timedelta(seconds=1)
    if fresh_metadata:
        _report(states, clock)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    clock[0] += _grace()
    _report(states, clock)
    asyncio.run(sensor.async_update())
    assert len(sensor.hass.services.calls) == 2


@pytest.mark.parametrize(
    "report_kind", ["early", "restored", "old", "at_event", "late"]
)
def test_start_delay_applies_even_if_report_arrives_before_handler(
    control, report_kind
):
    sensor, states, clock = control
    event = SimpleNamespace(time_fired=clock[0])
    clock[0] += timedelta(seconds=1)
    _report(states, clock, **({"restored": True} if report_kind == "restored" else {}))
    if report_kind in ("old", "at_event"):
        for key in ("sensor.indoor", "sensor.outdoor"):
            states[key].last_reported = event.time_fired - timedelta(
                seconds=1 if report_kind == "old" else 0
            )
    elif report_kind == "late":
        for key in ("sensor.indoor", "sensor.outdoor"):
            states[key].last_reported = event.time_fired
    clock[0] += timedelta(seconds=1)
    asyncio.run(sensor._handle_ha_started(event))
    assert sensor.hass.services.calls == []
    clock[0] = event.time_fired + _grace()
    asyncio.run(sensor.async_update())
    if report_kind == "restored":
        assert sensor.hass.services.calls == []
    else:
        assert sensor.extra_state_attributes["mode"] == MODE_PI
        assert len(sensor.hass.services.calls) == 2


@pytest.mark.parametrize("event_time", [None, "invalid", "naive", "future"])
def test_start_invalid_event_time_uses_conservative_now(control, event_time):
    sensor, states, clock = control
    if event_time == "naive":
        event_time = clock[0].replace(tzinfo=None)
    elif event_time == "future":
        event_time = clock[0] + timedelta(days=1)
    _report(states, clock)
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=event_time)))
    assert sensor.hass.services.calls == []
    clock[0] += timedelta(seconds=1)
    _report(states, clock)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    clock[0] += _grace() - timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert len(sensor.hass.services.calls) == 2


def _prepare_reload(sensor, monkeypatch):
    sensor.hass.is_running = True
    subscriptions = []
    sensor.hass.bus = SimpleNamespace(
        async_listen_once=lambda *args: subscriptions.append(args)
    )
    sensor._config_entry.add_update_listener = lambda callback: lambda: None

    async def no_extra():
        return None

    monkeypatch.setattr(sensor, "async_get_last_extra_data", no_extra, raising=False)
    return subscriptions


@pytest.mark.parametrize("report_age", [timedelta(0), timedelta(hours=3)])
def test_reload_uses_live_unchanged_values(control, monkeypatch, report_age):
    """#290: change-only sensors must not hold a reload in safe mode."""
    sensor, states, clock = control
    _report(states, clock)
    for key in ("sensor.indoor", "sensor.outdoor"):
        states[key].last_reported = clock[0] - report_age
    subscriptions = _prepare_reload(sensor, monkeypatch)
    asyncio.run(sensor.async_added_to_hass())
    assert subscriptions == []  # HA is already running
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2


def test_reload_still_rejects_restored_values(control, monkeypatch):
    sensor, states, clock = control
    _report(states, clock, restored=True)
    _prepare_reload(sensor, monkeypatch)
    asyncio.run(sensor.async_added_to_hass())
    assert sensor.state is None
    assert sensor.hass.services.calls == []
    clock[0] += timedelta(seconds=1)
    _report(states, clock)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2


def _grace():
    return timedelta(minutes=STARTUP_REPORT_GRACE_MINUTES)


def test_start_grace_releases_change_only_sensor(control):
    """#290: a silent sensor is accepted once the startup window has elapsed."""
    sensor, states, clock = control
    _report(states, clock)  # Last report before HA start, never repeated.
    event = SimpleNamespace(time_fired=clock[0])
    asyncio.run(sensor._handle_ha_started(event))
    assert sensor.hass.services.calls == []
    clock[0] += _grace() - timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    assert sensor.extra_state_attributes["mode"] != MODE_PI
    clock[0] += timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2
    assert sensor._temperature_reported_after is None


def test_start_grace_is_measured_from_start_event(control):
    sensor, states, clock = control
    _report(states, clock)
    event = SimpleNamespace(time_fired=clock[0])
    clock[0] += timedelta(minutes=1)  # Handler runs after the event.
    asyncio.run(sensor._handle_ha_started(event))
    clock[0] = event.time_fired + _grace()
    asyncio.run(sensor.async_update())
    assert len(sensor.hass.services.calls) == 2


@pytest.mark.parametrize("value", ["unavailable", "unknown", "nan"])
def test_start_grace_does_not_accept_restored_or_invalid(control, value):
    sensor, states, clock = control
    _report(states, clock, restored=True)
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=clock[0])))
    clock[0] += _grace()
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    _report(states, clock)
    states["sensor.indoor"].state = value
    asyncio.run(sensor.async_update())
    # Safe mode may pass through the real outdoor value, never a PI output.
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert "indoor sensor" in sensor.extra_state_attributes["status"]
    states["sensor.indoor"].state = "21"
    clock[0] += timedelta(minutes=1)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI


def test_fresh_report_within_grace_does_not_skip_delay(control):
    sensor, states, clock = control
    _report(states, clock)
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=clock[0])))
    clock[0] += timedelta(seconds=30)
    _report(states, clock)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    assert sensor._temperature_reported_after is not None
    clock[0] += timedelta(seconds=30)
    asyncio.run(sensor.async_update())
    assert len(sensor.hass.services.calls) == 2
    assert sensor._temperature_reported_after is None


def test_before_ha_start_sends_nothing(control):
    sensor, _, _ = control
    sensor.hass.is_running = False
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []


@pytest.mark.parametrize("stage", ["prices", "forecast"])
@pytest.mark.parametrize("value", ["unavailable", "unknown", "nan"])
def test_invalid_input_during_calculation_aborts(control, monkeypatch, stage, value):
    sensor, states, _ = control

    async def prices(cfg, now):
        states["sensor.outdoor"].state = value
        return [], [], 60, 0

    async def forecast():
        states["sensor.outdoor"].state = value
        return []

    monkeypatch.setattr(
        sensor,
        "_get_prices" if stage == "prices" else "_forecast_temps",
        prices if stage == "prices" else forecast,
    )
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    assert sensor.state is None
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert sensor.extra_state_attributes["temperature_input_status"] == "interrupted"
    assert sensor.extra_state_attributes["receiver_state"] == "unverified"


@pytest.mark.parametrize("stage", ["prices", "forecast"])
def test_large_qualified_change_before_calculation_never_sends_stale_temperature(
    control, monkeypatch, stage
):
    """Retain stale-command protection without treating valid data as missing."""
    sensor, states, _ = control

    async def prices(cfg, now):
        states["sensor.outdoor"].state = "-10"
        return [], [], 60, 0

    async def forecast():
        states["sensor.outdoor"].state = "-10"
        return []

    monkeypatch.setattr(
        sensor,
        "_get_prices" if stage == "prices" else "_forecast_temps",
        prices if stage == "prices" else forecast,
    )
    asyncio.run(sensor.async_update())
    assert sensor.state == -10.0
    assert [call[2]["value"] for call in sensor.hass.services.calls] == [-10.0, -10.0]
    assert sensor.extra_state_attributes["outdoor_temperature"] == -10.0
    if stage == "prices":
        # Missing price data still triggers real outdoor passthrough.
        assert sensor.extra_state_attributes["mode"] == MODE_SAFE
        assert "No price data" in sensor.extra_state_attributes["status"]
        assert sensor.extra_state_attributes["receiver_state"] == "unverified"
    else:
        assert sensor.extra_state_attributes["mode"] == MODE_PI
        assert sensor.extra_state_attributes["status"] == "ok"


def test_loss_between_gos_and_ohmigo_blocks_second_write(control):
    sensor, states, _ = control
    calls = sensor.hass.services.calls

    async def dispatch(domain, service, data, blocking=False):
        calls.append((domain, service, data))
        states["sensor.outdoor"].state = "unavailable"

    sensor.hass.services.async_call = dispatch
    asyncio.run(sensor.async_update())
    assert len(calls) == 1
    assert calls[0][0] == "test_output"
    assert sensor._ohmigo_last_push is None
    assert sensor.state is None
    assert sensor.extra_state_attributes["temperature_input_status"] == "interrupted"


def test_unavailable_then_recovery_preserves_intervals(control):
    sensor, states, clock = control
    asyncio.run(sensor.async_update())
    calls = list(sensor.hass.services.calls)
    states["sensor.outdoor"].state = "unavailable"
    clock[0] += timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert sensor.state is None
    assert sensor.hass.services.calls == calls
    states["sensor.outdoor"].state = "-4"
    clock[0] += timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert sensor.hass.services.calls == calls
    clock[0] += timedelta(minutes=10)
    asyncio.run(sensor.async_update())
    assert len(sensor.hass.services.calls) == len(calls) + 2


def test_source_change_during_calculation_aborts(control, monkeypatch):
    sensor, states, _ = control
    states["sensor.other"] = SimpleNamespace(state="-3.3", attributes={})

    async def forecast():
        sensor._config_entry.options["real_outdoor_entity"] = "sensor.other"
        return []

    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []


def test_unload_removes_pending_start_listener(control, monkeypatch):
    sensor, _, _ = control
    sensor.hass.is_running = False
    removed = []
    sensor.hass.bus = SimpleNamespace(
        async_listen_once=lambda *args: lambda: removed.append("start")
    )
    sensor._config_entry.add_update_listener = lambda callback: (
        lambda: removed.append("options")
    )

    async def no_extra():
        return None

    monkeypatch.setattr(sensor, "async_get_last_extra_data", no_extra, raising=False)
    asyncio.run(sensor.async_added_to_hass())
    asyncio.run(sensor.async_will_remove_from_hass())
    assert sorted(removed) == ["options", "start"]


def test_unload_during_calculation_blocks_dispatch(control, monkeypatch):
    sensor, _, _ = control

    async def forecast():
        await sensor.async_will_remove_from_hass()
        return []

    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    assert sensor.extra_state_attributes["temperature_input_status"] == "interrupted"


def test_overlapping_updates_do_not_duplicate_output(control):
    sensor, _, _ = control

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        calls = sensor.hass.services.calls

        async def dispatch(domain, service, data, blocking=False):
            calls.append((domain, service, data))
            if len(calls) == 1:
                started.set()
                await release.wait()

        sensor.hass.services.async_call = dispatch
        first = asyncio.create_task(sensor.async_update())
        await started.wait()
        try:
            await sensor.async_options_update_listener(
                sensor.hass, sensor._config_entry
            )
        finally:
            release.set()
            await first
        assert len(calls) == 2

    asyncio.run(scenario())


def test_update_gate_released_after_error(control, monkeypatch):
    sensor, _, _ = control

    async def failure():
        raise RuntimeError("synthetic calculation failure")

    monkeypatch.setattr(sensor, "_forecast_temps", failure)
    asyncio.run(sensor.async_update())
    assert sensor.state is None

    async def recovered():
        return []

    monkeypatch.setattr(sensor, "_forecast_temps", recovered)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2


def test_update_gate_released_after_cancellation(control, monkeypatch):
    sensor, _, _ = control

    async def scenario():
        started = asyncio.Event()
        waiting = asyncio.Event()

        async def delayed_forecast():
            started.set()
            await waiting.wait()

        monkeypatch.setattr(sensor, "_forecast_temps", delayed_forecast)
        task = asyncio.create_task(sensor.async_update())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert sensor.hass.services.calls == []

        async def recovered():
            return []

        monkeypatch.setattr(sensor, "_forecast_temps", recovered)
        await sensor.async_update()
        assert sensor.extra_state_attributes["mode"] == MODE_PI
        assert len(sensor.hass.services.calls) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("stage", ["prices", "forecast"])
def test_options_during_calculation_rerun_without_stale_dispatch(control, stage):
    sensor, _, _ = control
    sensor._prev_aggressiveness = 0
    sensor._pi._integral = 5.0

    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        passes = []

        async def prices(cfg, now):
            passes.append(cfg.get("electricity_price_entity"))
            if len(passes) == 2:
                assert sensor.hass.services.calls == []
            if stage == "prices" and len(passes) == 1:
                started.set()
                await release.wait()
            # A stale expensive source must never reach the receiver.
            category = "expensive" if len(passes) == 1 else "normal"
            return [1.0] * 24, [category] * 24, 60, 0

        async def forecast():
            if stage == "forecast" and len(passes) == 1:
                started.set()
                await release.wait()
            return []

        sensor._get_prices = prices
        sensor._forecast_temps = forecast
        task = asyncio.create_task(sensor.async_update())
        await started.wait()
        try:
            for suffix in ("one", "two"):
                sensor._config_entry.options.update(
                    electricity_price_entity=f"sensor.price_{suffix}",
                    weather_entity=f"weather.{suffix}",
                )
                await sensor.async_options_update_listener(
                    sensor.hass, sensor._config_entry
                )
            assert sensor.hass.services.calls == []
        finally:
            release.set()
            await task
        assert passes == ["sensor.price", "sensor.price_two"]
        assert sensor._pi._integral == 5.0
        assert sensor.extra_state_attributes["mode"] == MODE_PI
        assert len(sensor.hass.services.calls) == 2
        assert sensor._ohmigo_last_push is not None

    asyncio.run(scenario())


@pytest.mark.parametrize("stage", ["prices", "forecast", "dispatch"])
@pytest.mark.parametrize("source,value", [("indoor", "21.01"), ("outdoor", "-3.35")])
def test_normal_temperature_update_does_not_interrupt_control(
    control, monkeypatch, stage, source, value
):
    """Ordinary reports must not turn a live controller into SAFE MODE."""
    sensor, states, _ = control
    original_prices = sensor._get_prices
    original_dispatch = sensor.hass.services.async_call

    async def prices(cfg, now):
        states[f"sensor.{source}"].state = value
        return await original_prices(cfg, now)

    async def forecast():
        states[f"sensor.{source}"].state = value
        return []

    async def dispatch(domain, service, data, blocking=False):
        await original_dispatch(domain, service, data, blocking)
        states[f"sensor.{source}"].state = value

    if stage == "prices":
        monkeypatch.setattr(sensor, "_get_prices", prices)
    elif stage == "forecast":
        monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    else:
        monkeypatch.setattr(sensor.hass.services, "async_call", dispatch)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2
    # Reports during asynchronous preparation feed the latest approved
    # control snapshot. Later reports are handled in the following cycle.
    if stage != "dispatch":
        key = f"{source}_temperature"
        assert sensor.extra_state_attributes[key] == float(value)
        assert sensor._input_temperatures[key] == float(value)


def test_startup_waits_full_minute_even_with_fresh_reports(control):
    sensor, states, clock = control
    _report(states, clock)
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=clock[0])))
    clock[0] += timedelta(seconds=59)
    _report(states, clock)
    asyncio.run(sensor.async_update())
    assert sensor.hass.services.calls == []
    assert sensor.extra_state_attributes["status"] == "starting"
    clock[0] += timedelta(seconds=1)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2


def test_startup_retries_missing_inputs_and_cancels_when_live(control, monkeypatch):
    from custom_components.pumpsteer import sensor as sensor_module

    sensor, states, clock = control
    listeners = []

    def subscribe(hass, callback, interval):
        assert interval == timedelta(seconds=15)
        listeners.append(callback)
        return lambda: listeners.remove(callback)

    monkeypatch.setattr(sensor_module, "async_track_time_interval", subscribe)
    _report(states, clock)
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=clock[0])))
    assert len(listeners) == 1
    clock[0] += timedelta(seconds=45)
    asyncio.run(listeners[0](clock[0]))
    assert sensor.extra_state_attributes["status"] == "starting"
    assert sensor.hass.services.calls == []
    clock[0] += timedelta(seconds=15)
    asyncio.run(listeners[0](clock[0]))
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert sensor.hass.services.calls == []
    assert len(listeners) == 1
    clock[0] += timedelta(seconds=15)
    states["sensor.outdoor"].state = "-3.3"
    _report(states, clock)
    asyncio.run(listeners[0](clock[0]))
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert len(sensor.hass.services.calls) == 2
    assert listeners == []


def test_startup_retry_is_cancelled_on_unload(control, monkeypatch):
    from custom_components.pumpsteer import sensor as sensor_module

    sensor, states, clock = control
    listeners = []

    def subscribe(hass, callback, interval):
        listeners.append(callback)
        return lambda: listeners.remove(callback)

    monkeypatch.setattr(sensor_module, "async_track_time_interval", subscribe)
    _report(states, clock)
    asyncio.run(sensor._handle_ha_started(SimpleNamespace(time_fired=clock[0])))
    callback = listeners[0]
    asyncio.run(sensor.async_will_remove_from_hass())
    assert listeners == []
    clock[0] += timedelta(minutes=1)
    asyncio.run(callback(clock[0]))
    assert sensor.hass.services.calls == []


def test_indoor_loss_before_dispatch_uses_live_outdoor_fallback(control, monkeypatch):
    sensor, states, _ = control

    async def forecast():
        states["sensor.indoor"].state = "unavailable"
        return []

    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    asyncio.run(sensor.async_update())
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert sensor.state == -3.3
    assert len(sensor.hass.services.calls) == 2
    assert sensor.hass.services.calls[0][2]["value"] == -3.3
    assert sensor.hass.services.calls[1][2]["value"] == -3.3


def test_controller_status_survives_unavailable_temperature(control):
    from custom_components.pumpsteer import sensor as sensor_module

    sensor, states, _ = control
    status = sensor_module.PumpSteerControllerStatusSensor(sensor)
    status.hass = sensor.hass
    status.async_write_ha_state = lambda: None
    asyncio.run(status.async_added_to_hass())
    states["sensor.outdoor"].state = "unavailable"
    asyncio.run(sensor.async_update())
    assert sensor.available is False
    assert status.available is True
    assert status.native_value == MODE_SAFE
    assert status.extra_state_attributes["receiver_state"] == "unverified"
    states["sensor.outdoor"].state = "-3.3"
    asyncio.run(sensor.async_update())
    assert status.native_value == MODE_PI
    assert "receiver_state" not in status.extra_state_attributes


@pytest.mark.parametrize("stage", ["prices", "forecast", "generic", "number"])
@pytest.mark.parametrize("source", ["indoor", "outdoor"])
def test_valid_weighted_report_keeps_controller_available(
    control, monkeypatch, stage, source
):
    """A legitimate report can exceed 0.1 C without any source disappearing."""
    from custom_components.pumpsteer import sensor as sensor_module

    sensor, states, clock = control
    cfg = sensor._config_entry.options
    cfg.update(
        indoor_temp_entity_2="sensor.room2",
        indoor_temp_weight_1=3,
        indoor_temp_weight_2=1,
        outdoor_source_mode="weighted",
        outdoor_sensor_weight=3,
        outdoor_weather_weight=1,
        weather_entity="weather.example",
        ohmigo_interval_minutes=3,
    )
    states["sensor.indoor"].state = "21.61"
    states["sensor.room2"] = SimpleNamespace(state="20.78", attributes={})
    states["weather.example"] = SimpleNamespace(
        state="rainy",
        attributes={"temperature": -3.3, "temperature_unit": "°C"},
        last_reported=clock[0],
    )
    original_prices = sensor._get_prices
    original_dispatch = sensor.hass.services.async_call
    status = sensor_module.PumpSteerControllerStatusSensor(sensor)
    status.hass = sensor.hass
    status.async_write_ha_state = lambda: None
    asyncio.run(status.async_added_to_hass())

    def report():
        # Both changes move the weighted average by 0.12 C.
        states[f"sensor.{source}"].state = "21.77" if source == "indoor" else "-3.14"

    async def prices(cfg, now):
        if stage == "prices":
            report()
        return await original_prices(cfg, now)

    async def forecast():
        if stage == "forecast":
            report()
        return []

    async def dispatch(domain, service, data, blocking=False):
        await original_dispatch(domain, service, data, blocking)
        if (stage == "generic" and domain == "test_output") or (
            stage == "number" and domain == "number"
        ):
            report()

    monkeypatch.setattr(sensor, "_get_prices", prices)
    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    monkeypatch.setattr(sensor.hass.services, "async_call", dispatch)
    asyncio.run(sensor.async_update())
    attrs = sensor.extra_state_attributes
    assert sensor.available
    assert attrs["mode"] == MODE_PI
    assert status.native_value == MODE_PI
    assert attrs["price_category"] == "normal"
    if stage in ("prices", "forecast"):
        assert attrs[f"{source}_temperature"] == pytest.approx(
            21.5225 if source == "indoor" else -3.18
        )
        assert len(sensor.hass.services.calls) == 2
        assert attrs["status"] == "ok"
    else:
        expected_calls = 1 if stage == "generic" else 2
        assert len(sensor.hass.services.calls) == expected_calls
        assert attrs["temperature_input_status"] == "updated_during_dispatch"
        assert attrs["receiver_state"] == "unverified"
        assert status.extra_state_attributes["receiver_state"] == "unverified"
        # The published calculation remains the qualified snapshot, not an
        # assertion that the receiver accepted a fresh value.
        assert attrs[f"{source}_temperature"] == pytest.approx(
            21.4025 if source == "indoor" else -3.3
        )
    clock[0] += timedelta(seconds=30)
    asyncio.run(sensor.async_update())
    assert sensor.available
    assert sensor.extra_state_attributes["mode"] == MODE_PI
    assert sensor.extra_state_attributes[f"{source}_temperature"] == pytest.approx(
        21.5225 if source == "indoor" else -3.18
    )


def test_drift_does_not_hide_simultaneous_invalid_outdoor(control):
    sensor, states, _ = control
    calls = sensor.hass.services.calls

    async def dispatch(domain, service, data, blocking=False):
        calls.append((domain, service, data))
        states["sensor.indoor"].state = "21.2"
        states["sensor.outdoor"].state = "unavailable"

    sensor.hass.services.async_call = dispatch
    asyncio.run(sensor.async_update())
    assert len(calls) == 1
    assert sensor.state is None
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert sensor.extra_state_attributes["temperature_input_status"] == "interrupted"


def test_repeated_preheat_reports_during_three_minute_pushes(control, monkeypatch):
    """Recreate repeated normal-price preheat dropouts at the Ohmigo cadence."""
    sensor, states, clock = control
    cfg = sensor._config_entry.options
    cfg.update(aggressiveness=3, ohmigo_interval_minutes=3)
    cfg.pop("modbus_service")
    states["sensor.indoor"].state = "21.0"

    async def prices(cfg, now):
        return [1.0] * 24, ["normal"] * 3 + ["expensive"] * 21, 60, 0

    async def forecast():
        return [0.0] * 6

    original = sensor.hass.services.async_call

    async def dispatch(domain, service, data, blocking=False):
        await original(domain, service, data, blocking)
        value = float(states["sensor.indoor"].state)
        states["sensor.indoor"].state = "21.15" if value == 21.0 else "21.0"

    monkeypatch.setattr(sensor, "_get_prices", prices)
    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    monkeypatch.setattr(sensor.hass.services, "async_call", dispatch)
    for _ in range(25):
        asyncio.run(sensor.async_update())
        assert sensor.available
        assert sensor.extra_state_attributes["mode"] == "preheating"
        assert sensor.extra_state_attributes["price_category"] == "normal"
        clock[0] += timedelta(seconds=30)
    assert len(sensor.hass.services.calls) == 5
    assert sensor._preheat_ramp > 0.0


def test_deferred_command_cannot_revive_and_later_loss_still_enters_safe_mode(
    control, monkeypatch
):
    """Distinguish a latched value change from a subsequently invalid source."""
    from custom_components.pumpsteer import sensor as sensor_module

    sensor, states, _ = control

    async def dispatch(hass, config_entry, value, previous, *, temperature_check, **_):
        assert temperature_check()
        states["sensor.indoor"].state = "21.2"
        assert not temperature_check()
        states["sensor.indoor"].state = "21"
        assert not temperature_check()  # A returned value is not a new grant.
        states["sensor.outdoor"].state = "unavailable"
        assert not temperature_check()
        states["sensor.outdoor"].state = "-3.3"
        assert not temperature_check()  # A true dropout remains latched.
        return previous

    monkeypatch.setattr(sensor_module, "async_push_ohmigo", dispatch)
    asyncio.run(sensor.async_update())
    assert sensor.state is None
    assert sensor.extra_state_attributes["mode"] == MODE_SAFE
    assert sensor.extra_state_attributes["temperature_input_status"] == "interrupted"
    assert sensor.hass.services.calls == []


def test_new_indoor_value_below_comfort_floor_prevents_brake(control, monkeypatch):
    sensor, states, _ = control
    sensor._config_entry.options["aggressiveness"] = 3
    states["sensor.indoor"].state = "19.6"

    async def prices(cfg, now):
        return [1.0] * 24, ["expensive"] * 24, 60, 0

    async def forecast():
        states["sensor.indoor"].state = "19.4"
        return []

    monkeypatch.setattr(sensor, "_get_prices", prices)
    monkeypatch.setattr(sensor, "_forecast_temps", forecast)
    asyncio.run(sensor.async_update())
    attrs = sensor.extra_state_attributes
    assert attrs["mode"] == MODE_PI
    assert attrs["indoor_temperature"] == 19.4
    assert attrs["comfort_floor_c"] == 19.5
    assert attrs["brake_factor"] == 0
    assert sensor.state < -3.3  # PI supplies heat rather than applying a brake.


def test_valid_outdoor_report_during_safe_passthrough_stays_safe(control):
    sensor, states, _ = control
    states["sensor.indoor"].state = "unavailable"
    calls = sensor.hass.services.calls

    async def dispatch(domain, service, data, blocking=False):
        calls.append((domain, service, data))
        states["sensor.outdoor"].state = "-3.1"

    sensor.hass.services.async_call = dispatch
    asyncio.run(sensor.async_update())
    assert len(calls) == 1
    assert calls[0][2]["value"] == -3.3
    assert sensor.state == -3.3
    attrs = sensor.extra_state_attributes
    assert attrs["mode"] == MODE_SAFE
    assert "Missing sensors" in attrs["status"]
    assert attrs["receiver_state"] == "unverified"
    assert attrs["temperature_input_status"] == "updated_during_dispatch"
