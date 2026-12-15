"""Reproduce open findings from the independent PR #314 review.

Expected failures document behavior pending an approved production change.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer.hot_water import coordinator as coordinator_module
from custom_components.pumpsteer.hot_water.config import validate_hot_water_options
from custom_components.pumpsteer.hot_water.coordinator import (
    HotWaterCoordinator,
    _production,
    _temperature,
    _valid_safety_state,
)
from custom_components.pumpsteer.hot_water.entities import binary_entities
from custom_components.pumpsteer.hot_water.horizon_optimizer import HorizonDecision
from custom_components.pumpsteer.hot_water.price_planner import (
    PriceSlot,
    _cheapest_contiguous_window,
    extract_price_slots,
)
from custom_components.pumpsteer.hot_water.price_source import read_validated_prices
from custom_components.pumpsteer.hot_water.safety import DhwSafetySupervisor
from custom_components.pumpsteer.hot_water.thermal_model import (
    DhwThermalModel,
    ThermalEstimate,
)
from custom_components.pumpsteer.hot_water.usage_model import DhwUsageModel
from custom_components.pumpsteer.sensor import PumpSteerSensor


def _state(value, attributes=None, reported=None):
    return SimpleNamespace(
        state=value,
        attributes=attributes or {},
        last_reported=reported,
        last_updated=reported,
        last_changed=reported,
    )


def _runtime(states, options=None):
    hass = SimpleNamespace(
        states=SimpleNamespace(get=states.get),
        storage={},
    )
    entry = SimpleNamespace(entry_id="review", data={}, options=options or {})
    return hass, entry


def test_first_fallback_hour_uses_its_own_price():
    zone = ZoneInfo("Europe/Stockholm")
    midnight = datetime(2026, 10, 25, tzinfo=zone)
    items = []
    for index in range(25):
        start = datetime.fromtimestamp(
            midnight.timestamp() + index * 3600, timezone.utc
        )
        end = start + timedelta(hours=1)
        items.append(
            {
                "start": start.astimezone(zone).isoformat(),
                "end": end.astimezone(zone).isoformat(),
                "value": index,
            }
        )
    now = datetime(2026, 10, 25, 2, 15, fold=0, tzinfo=zone)
    hass, _ = _runtime({"sensor.price": _state("2", {"raw_today": items})})

    prices = read_validated_prices(
        hass, {"electricity_price_entity": "sensor.price"}, now
    )
    assert prices.current_price == 2
    assert prices.slots[0].price == 2


def test_fallback_window_can_use_first_repeated_hour():
    zone = ZoneInfo("Europe/Stockholm")
    first_start = datetime(2026, 10, 25, 2, fold=0, tzinfo=zone)
    first_end = datetime(2026, 10, 25, 2, fold=1, tzinfo=zone)
    window = _cheapest_contiguous_window(
        slots=(PriceSlot(first_start, first_end, 1.0),),
        now=first_start,
        deadline=first_end,
        required_minutes=30,
    )
    assert window is not None


def test_spring_window_does_not_invent_an_extra_hour():
    zone = ZoneInfo("Europe/Stockholm")
    start = datetime(2026, 3, 29, 1, 30, tzinfo=zone)
    end = datetime(2026, 3, 29, 3, 30, tzinfo=zone)
    window = _cheapest_contiguous_window(
        slots=(PriceSlot(start, end, 1.0),),
        now=start,
        deadline=end,
        required_minutes=90,
    )
    assert window is None


@pytest.mark.parametrize(
    ("minute_interval", "fold", "expected_index"),
    [(60, 0, 2), (60, 1, 3), (15, 0, 9), (15, 1, 13)],
)
def test_fallback_price_periods_remain_distinct(minute_interval, fold, expected_index):
    zone = ZoneInfo("Europe/Stockholm")
    midnight = datetime(2026, 10, 25, tzinfo=zone)
    count = 25 * 60 // minute_interval
    items = []
    for index in range(count):
        start = datetime.fromtimestamp(
            midnight.timestamp() + index * minute_interval * 60, timezone.utc
        )
        items.append(
            {
                "start": start.astimezone(zone).isoformat(),
                "end": (start + timedelta(minutes=minute_interval))
                .astimezone(zone)
                .isoformat(),
                "value": -1.0 if index == expected_index else float(index),
            }
        )
    now = datetime(2026, 10, 25, 2, 15, fold=fold, tzinfo=zone)
    hass, _ = _runtime({"sensor.price": _state("-1", {"raw_today": items})})

    prices = read_validated_prices(
        hass, {"electricity_price_entity": "sensor.price"}, now
    )
    assert prices.current_price == -1.0
    assert prices.slots[0].start.utcoffset() == timedelta(0)
    assert prices.slots[0].price == -1.0


@pytest.mark.parametrize("minute_interval", [60, 15])
def test_spring_price_periods_have_real_elapsed_duration(minute_interval):
    zone = ZoneInfo("Europe/Stockholm")
    midnight = datetime(2026, 3, 29, tzinfo=zone)
    count = 23 * 60 // minute_interval
    items = []
    for index in range(count):
        start = datetime.fromtimestamp(
            midnight.timestamp() + index * minute_interval * 60, timezone.utc
        )
        items.append(
            {
                "start": start.astimezone(zone).isoformat(),
                "end": (start + timedelta(minutes=minute_interval))
                .astimezone(zone)
                .isoformat(),
                "value": float(index),
            }
        )
    now = datetime(2026, 3, 29, 1, 30, tzinfo=zone)
    hass, _ = _runtime({"sensor.price": _state("1", {"raw_today": items})})

    prices = read_validated_prices(
        hass, {"electricity_price_entity": "sensor.price"}, now
    )
    assert prices.current_price is not None
    assert all(
        (slot.end - slot.start) == timedelta(minutes=minute_interval)
        for slot in prices.slots
    )


@pytest.mark.parametrize(
    ("day", "count", "minute_interval"),
    [
        (datetime(2026, 3, 29), 23, 60),
        (datetime(2026, 3, 29), 92, 15),
        (datetime(2026, 10, 25), 25, 60),
        (datetime(2026, 10, 25), 100, 15),
    ],
)
def test_numeric_price_days_use_actual_dst_length(day, count, minute_interval):
    zone = ZoneInfo("Europe/Stockholm")
    now = day.replace(hour=0, tzinfo=zone)
    slots = extract_price_slots(
        now=now,
        attributes={"today": [-0.5] * count},
    )
    assert len(slots) == count
    assert slots[-1].end - slots[0].start == timedelta(minutes=count * minute_interval)
    assert all(slot.price == -0.5 for slot in slots)


def test_unchanged_source_report_is_not_added_as_new_thermal_evidence(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass, entry = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    clock = [now]
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.dt_util.utcnow",
        lambda: clock[0],
    )
    asyncio.run(coordinator._async_update_data())
    clock[0] += timedelta(minutes=5)
    asyncio.run(coordinator._async_update_data())

    assert coordinator.thermal_model.observation_count == 1


def test_new_equal_temperature_report_is_distinct_evidence(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    tank = _state("52", {"unit_of_measurement": "°C"}, now)
    hass, entry = _runtime(
        {"sensor.tank": tank}, {"hot_water_temperature_entity": "sensor.tank"}
    )
    coordinator = HotWaterCoordinator(hass, entry)
    clock = [now]
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: clock[0])
    asyncio.run(coordinator._async_update_data())
    clock[0] += timedelta(minutes=5)
    tank.last_reported = clock[0]
    asyncio.run(coordinator._async_update_data())
    asyncio.run(coordinator._async_update_data())

    assert coordinator.thermal_model.observation_count == 2
    assert len(coordinator.usage_model.as_dict()["samples"]) == 2
    restored = DhwThermalModel()
    restored.restore(coordinator.thermal_model.as_dict())
    assert restored.add_observation(clock[0].timestamp(), 52.0) is False


def test_tank_reading_without_recent_liveness_proof_cannot_authorize_blocking():
    now = datetime.now(timezone.utc)
    state = _state(
        "52",
        {"unit_of_measurement": "°C"},
        now - timedelta(hours=23),
    )
    assert _temperature(state, now) is None


def test_unchanged_reports_do_not_extend_temperature_trust():
    now = datetime.now(timezone.utc)
    state = _state("52", {"unit_of_measurement": "°C"}, now)
    state.last_updated = now - timedelta(hours=4)
    state.last_changed = now - timedelta(hours=4)
    assert _temperature(state, now) is None


def test_old_production_state_is_not_treated_as_current():
    old = datetime.now(timezone.utc) - timedelta(days=2)
    assert _production(_state("on", reported=old)) is None


def test_non_power_sensor_is_not_accepted_as_production_signal():
    assert (
        _production(
            _state("100", {"unit_of_measurement": "°C"}, datetime.now(timezone.utc))
        )
        is None
    )


def test_production_source_selector_rejects_non_power_units():
    hass, _ = _runtime({"sensor.wrong": _state("100", {"unit_of_measurement": "°C"})})
    errors = validate_hot_water_options(
        hass,
        {"hot_water_enabled": True, "hot_water_production_entity": "sensor.wrong"},
    )
    assert errors == {"hot_water_production_entity": "unsupported_unit"}


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [("100", "W", True), ("0.1", "kW", True), ("20", "W", False)],
)
def test_power_production_signal_uses_validated_units(value, unit, expected):
    now = datetime.now(timezone.utc)
    state = _state(value, {"unit_of_measurement": unit}, now)
    state.entity_id = "sensor.dhw_power"
    assert _production(state, now) is expected


def test_configured_unavailable_production_vetoes_blocking(monkeypatch):
    now = datetime.now(timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
        "binary_sensor.producing": _state("unavailable", reported=now),
    }
    hass, entry = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "hot_water_production_entity": "binary_sensor.producing",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = now.timestamp() - 1
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10),
    )
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)

    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False
    assert data["reason"] == "production_signal_unavailable"


def test_shutdown_clears_a_previous_block_request():
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {"block": True}
    block = binary_entities(coordinator, entry)[0]
    assert block.is_on is True

    asyncio.run(coordinator.async_shutdown())
    assert block.is_on is False


def test_block_request_expires_and_notifies_without_another_refresh(monkeypatch):
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    monkeypatch.setattr(
        coordinator_module, "REQUEST_VALIDITY_SECONDS", 0.05, raising=False
    )

    async def calculated():
        return {"block": True, "extra_hot_water": False, "reason": "review"}

    async def scenario():
        monkeypatch.setattr(coordinator, "_calculate", calculated)
        notified = []
        coordinator.async_add_listener(lambda: notified.append(coordinator.data))
        await coordinator.async_refresh()
        block = binary_entities(coordinator, entry)[0]
        assert block.is_on is True
        await asyncio.sleep(0.1)
        assert block.is_on is False
        assert len(notified) >= 2
        await coordinator.async_shutdown()

    asyncio.run(scenario())


def test_cancelled_calculation_revokes_prior_block_request(monkeypatch):
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {"block": True}

    async def scenario():
        started = asyncio.Event()

        async def interrupted():
            started.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(coordinator, "_calculate", interrupted)
        task = asyncio.create_task(coordinator._async_update_data())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert coordinator.data["block"] is False

    asyncio.run(scenario())


@pytest.mark.parametrize("signal", ["on", "unavailable"])
def test_hygiene_signal_prevents_block_request(monkeypatch, signal):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
        "binary_sensor.hygiene": _state(signal, reported=now),
    }
    hass, entry = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "hot_water_hygiene_entity": "binary_sensor.hygiene",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = now.timestamp() - 1
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10),
    )
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)

    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False


def test_hygiene_change_immediately_revokes_and_unsubscribes(monkeypatch):
    now = datetime.now(timezone.utc)
    hass, entry = _runtime({}, {"hot_water_hygiene_entity": "binary_sensor.hygiene"})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {"block": True}
    captured = {}

    def track(hass, entity_ids, callback):
        captured["entities"] = entity_ids
        captured["callback"] = callback

        def unsubscribe():
            captured["unsubscribed"] = True

        return unsubscribe

    monkeypatch.setattr(coordinator_module, "async_track_state_change_event", track)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator.start_hygiene_listener()
    assert captured["entities"] == ["binary_sensor.hygiene"]
    captured["callback"](
        SimpleNamespace(data={"new_state": _state("on", reported=now)})
    )
    assert coordinator.data["block"] is False
    assert coordinator.data["reason"] == "hygiene_program_active"

    asyncio.run(coordinator.async_shutdown())
    assert captured["unsubscribed"] is True


def test_short_sensor_gap_cannot_restart_absolute_hold_limit():
    supervisor = DhwSafetySupervisor()

    def evaluate(now, temperature):
        return supervisor.evaluate(
            now=now,
            temperature=temperature,
            absolute_minimum=40,
            comfort_minimum=45,
            normal_target=50,
            proposed_intent="hold",
            proposed_reason="price_hold",
        )

    assert evaluate(0, 52).intent == "hold"
    assert evaluate(11 * 3600, None).intent == "normal"
    assert evaluate(11 * 3600 + 60, 52).intent == "hold"
    expired = evaluate(12 * 3600 + 60, 52)
    assert expired.intent == "normal"
    assert expired.reason == "absolute_hold_duration_reached"


def test_wall_clock_jump_cannot_renew_block_request(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    clock = [now]
    monotonic = [1000.0]
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: clock[0])
    monkeypatch.setattr(
        coordinator_module, "monotonic", lambda: monotonic[0], raising=False
    )

    async def calculated():
        return {"block": True, "extra_hot_water": False, "reason": "price_hold"}

    monkeypatch.setattr(coordinator, "_calculate", calculated)
    assert asyncio.run(coordinator._async_update_data())["block"] is True
    clock[0] += timedelta(days=1)
    monotonic[0] += 30
    result = asyncio.run(coordinator._async_update_data())
    assert result["block"] is False


def test_dhw_source_change_does_not_reload_house_controller(monkeypatch):
    reloaded = []

    async def sync_panel(*args, **kwargs):
        pass

    async def reload(entry_id):
        reloaded.append(entry_id)

    monkeypatch.setattr(pumpsteer, "_async_sync_panel", sync_panel)
    monkeypatch.setattr(pumpsteer, "configured_relay_entity", lambda entry: "")
    entry = SimpleNamespace(
        entry_id="review",
        data={},
        options={"hot_water_temperature_entity": "sensor.new"},
    )
    hass = SimpleNamespace(
        data={
            "pumpsteer": {
                "review": {
                    "relay_entity": "",
                    "hot_water_options": (False, "sensor.old", "", ""),
                    "hot_water_transition_lock": asyncio.Lock(),
                }
            }
        },
        config_entries=SimpleNamespace(async_reload=reload),
    )

    asyncio.run(pumpsteer._async_options_updated(hass, entry))
    assert reloaded == []


def test_new_house_sensor_instance_starts_with_empty_pi_integral():
    hass, entry = _runtime({})
    old = PumpSteerSensor(hass, entry)
    old._pi._integral = 3.0

    replacement = PumpSteerSensor(hass, entry)
    assert replacement._pi._integral == 0.0


def test_future_thermal_history_is_rejected_on_restore():
    model = DhwThermalModel()
    future = datetime.now(timezone.utc).timestamp() + 365 * 86400
    model.restore({"observations": [{"timestamp": future, "temperature": 52.0}]})
    assert model.observation_count == 0


def test_restore_keeps_valid_thermal_rows_while_rejecting_corruption():
    now = datetime.now(timezone.utc).timestamp()
    model = DhwThermalModel()
    model.restore(
        {
            "observations": [
                {"timestamp": now - 600, "temperature": 52.0},
                {"timestamp": now - 600, "temperature": 52.0},
                {"timestamp": now + 86400, "temperature": 52.0},
                {"timestamp": now - 300, "temperature": float("nan")},
                {"timestamp": True, "temperature": 52.0},
                "broken",
            ]
        },
        now=now,
    )
    assert model.observation_count == 1
    corrupt = DhwThermalModel()
    corrupt.restore({"observations": "broken"})
    assert corrupt.observation_count == 0


def test_restore_keeps_valid_usage_rows_while_rejecting_corruption():
    now = datetime.now(timezone.utc)
    day_type = "weekend" if now.weekday() >= 5 else "weekday"
    good = {
        "timestamp": now.timestamp() - 600,
        "temperature": 52.0,
        "day_type": day_type,
        "hour": now.hour,
        "date_key": now.date().isoformat(),
        "heating_active": False,
    }
    model = DhwUsageModel()
    model.restore(
        {
            "samples": [
                good,
                {**good, "timestamp": now.timestamp() + 86400},
                {**good, "hour": 25},
                {**good, "temperature": float("inf")},
                None,
            ],
            "events": "broken",
        },
        now=now.timestamp(),
    )
    assert len(model.as_dict()["samples"]) == 1
    assert model.as_dict()["events"] == []


def test_incomplete_or_future_safety_state_is_rejected():
    now = datetime.now(timezone.utc).timestamp()
    valid = DhwSafetySupervisor().as_dict()
    assert _valid_safety_state(valid)
    assert not _valid_safety_state({"hold_since": now})
    assert not _valid_safety_state({**valid, "hold_since": now + 86400})
    assert not _valid_safety_state({**valid, "hold_lockout_until": now + 86400})


def test_pending_calculation_cannot_republish_revoked_request(monkeypatch):
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)

    async def calculation():
        coordinator.revoke("hygiene_program_active")
        return {"block": True}

    monkeypatch.setattr(coordinator, "_calculate", calculation)
    result = asyncio.run(coordinator._async_update_data())
    assert result["block"] is False
    assert result["reason"] == "hygiene_program_active"


def test_house_options_listener_skips_hot_water_only_edit(monkeypatch):
    hass, entry = _runtime({})
    house = PumpSteerSensor(hass, entry)

    async def unexpected_update():
        pytest.fail("DHW-only edit ran the house control cycle")

    monkeypatch.setattr(house, "async_update", unexpected_update)
    entry.options["hot_water_enabled"] = True
    asyncio.run(house.async_options_update_listener(hass, entry))
