"""Exercise the advisory module with Home Assistant boundaries stubbed."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer import sensor as sensor_module
from custom_components.pumpsteer.hot_water.config import validate_hot_water_options
from custom_components.pumpsteer.hot_water.coordinator import (
    HotWaterCoordinator,
    _temperature,
)
from custom_components.pumpsteer.hot_water.horizon_optimizer import HorizonDecision
from custom_components.pumpsteer.hot_water.thermal_model import ThermalEstimate
from custom_components.pumpsteer.hot_water.thermal_model import DhwThermalModel
from custom_components.pumpsteer.hot_water.usage_model import DhwUsageModel
from custom_components.pumpsteer.hot_water.entities import (
    binary_entities,
    sensor_entities,
)
from custom_components.pumpsteer.hot_water.price_source import read_validated_prices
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
    calls = []
    hass = SimpleNamespace(
        states=SimpleNamespace(get=states.get),
        storage={},
        services=SimpleNamespace(async_call=lambda *args, **kwargs: calls.append(args)),
    )
    entry = SimpleNamespace(entry_id="dhw-test", data={}, options=options or {})
    return hass, entry, calls


@pytest.mark.parametrize("outdoor", ["5", "25"])
def test_house_control_is_identical_with_hot_water_enabled_and_failing(
    monkeypatch, outdoor
):
    """The independent module cannot alter PI, braking or summer output."""
    now = datetime(2026, 10, 11, 7, tzinfo=timezone.utc)
    states = {
        "sensor.indoor": _state("20.5"),
        "sensor.outdoor": _state(outdoor),
        "sensor.price": _state("1", {"today": [1.0] * 96}),
    }
    options = {
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.price",
        "target_temperature": 21,
        "summer_threshold": 18,
        "aggressiveness": 3,
        "house_inertia": 2,
        "preheat_boost_enabled": False,
    }
    hass, entry, calls = _runtime(states, options)
    disabled = PumpSteerSensor(hass, entry)
    enabled_entry = SimpleNamespace(
        entry_id=entry.entry_id,
        data={},
        options={**options, "hot_water_enabled": True},
    )
    enabled = PumpSteerSensor(hass, enabled_entry)
    coordinator = HotWaterCoordinator(hass, enabled_entry)
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: (_ for _ in ()).throw(RuntimeError("model failure")),
    )
    monkeypatch.setattr(sensor_module.dt_util, "now", lambda: now)
    for minute in (0, 60, 61, 90):
        current = now + timedelta(minutes=minute)
        monkeypatch.setattr(sensor_module.dt_util, "now", lambda: current)
        asyncio.run(disabled._do_update())
        asyncio.run(coordinator._async_update_data())
        asyncio.run(enabled._do_update())
        assert enabled.state == disabled.state
        assert enabled._pi._integral == disabled._pi._integral
        for field in ("mode", "brake_factor", "pi_i_term", "preheat_active"):
            assert enabled.extra_state_attributes.get(field) == (
                disabled.extra_state_attributes.get(field)
            )
    assert calls == []


@pytest.mark.parametrize(
    "value", ["unknown", "unavailable", "nan", "inf", "-inf", "-5", "100"]
)
def test_invalid_temperature_never_requests_blocking(value):
    hass, entry, calls = _runtime(
        {"sensor.tank": _state(value, {"unit_of_measurement": "°C"})},
        {"hot_water_temperature_entity": "sensor.tank"},
    )
    coordinator = HotWaterCoordinator(hass, entry)
    assert coordinator.charge.assist_planned is False
    asyncio.run(coordinator.async_initialize())
    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False
    assert data["extra_hot_water"] is False
    assert data["reason"] == "fail_open_missing_temperature"
    assert calls == []


def test_temperature_age_and_restored_state_fail_open_without_short_timeout():
    now = datetime.now(timezone.utc)
    attrs = {"unit_of_measurement": "°C"}
    assert _temperature(_state("52", attrs, now - timedelta(hours=2)), now) == 52
    assert _temperature(_state("52", attrs, now - timedelta(hours=25)), now) is None
    assert _temperature(_state("52", {**attrs, "restored": True}, now), now) is None


def test_sensor_options_require_explicit_celsius_source():
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}),
        "sensor.fahrenheit": _state("125", {"unit_of_measurement": "°F"}),
        "binary_sensor.producing": _state("off"),
    }
    hass, _, _ = _runtime(states)
    assert validate_hot_water_options(hass, {"hot_water_enabled": False}) == {}
    assert validate_hot_water_options(
        hass,
        {
            "hot_water_enabled": True,
            "hot_water_temperature_entity": "sensor.fahrenheit",
        },
    ) == {"hot_water_temperature_entity": "unsupported_unit"}
    assert (
        validate_hot_water_options(
            hass,
            {
                "hot_water_enabled": True,
                "hot_water_temperature_entity": "sensor.tank",
                "hot_water_production_entity": "binary_sensor.producing",
            },
        )
        == {}
    )


def test_price_adapter_rejects_partial_day_and_keeps_negative_prices():
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    state = _state("-0.2", {"today": [-0.2] * 24})
    hass, _, _ = _runtime({"sensor.price": state})
    config = {"electricity_price_entity": "sensor.price"}
    valid = read_validated_prices(hass, config, now)
    assert valid.current_price == -0.2
    assert len(valid.slots) == 12
    state.attributes["today"] = [-0.2] * 23
    invalid = read_validated_prices(hass, config, now)
    assert invalid.current_price is None
    assert invalid.slots == ()


def test_price_adapter_rejects_unavailable_state_with_cached_attributes():
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    hass, _, _ = _runtime(
        {"sensor.price": _state("unavailable", {"today": [1.0] * 24})}
    )
    prices = read_validated_prices(
        hass, {"electricity_price_entity": "sensor.price"}, now
    )
    assert prices.current_price is None
    assert prices.slots == ()


def test_price_adapter_keeps_repeated_dst_hour_in_real_time_order():
    zone = ZoneInfo("Europe/Stockholm")
    now = datetime(2026, 10, 25, 3, 15, tzinfo=zone)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    items = []
    for index in range(25):
        start = datetime.fromtimestamp(
            midnight.timestamp() + index * 3600, timezone.utc
        )
        end = datetime.fromtimestamp(
            midnight.timestamp() + (index + 1) * 3600, timezone.utc
        )
        items.append(
            {
                "start": start.astimezone(zone).isoformat(),
                "end": end.astimezone(zone).isoformat(),
                "value": index,
            }
        )
    hass, _, _ = _runtime(
        {"sensor.price": _state("4", {"raw_today": list(reversed(items))})}
    )
    prices = read_validated_prices(
        hass, {"electricity_price_entity": "sensor.price"}, now
    )
    assert prices.current_price == 4
    assert len(prices.slots) == 21


def test_valid_temperature_without_learned_model_stays_open():
    now = datetime.now(timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass, entry, calls = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    asyncio.run(coordinator.async_initialize())
    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False
    assert data["reason"] != "coordinator_error"
    assert data["confidence"] < 50
    assert calls == []


def test_safety_reviewed_block_request_releases_at_comfort_limit(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass, entry, calls = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
            "real_outdoor_entity": "sensor.summer",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = now.timestamp() + 10 * 60
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10),
    )
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.dt_util.utcnow",
        lambda: now,
    )
    asyncio.run(coordinator.async_initialize())
    startup = asyncio.run(coordinator._async_update_data())
    assert startup["block"] is False
    assert startup["reason"] == "startup_verification"
    coordinator._startup_block_until = now.timestamp() - 1
    holding = asyncio.run(coordinator._async_update_data())
    assert holding["block"] is True
    assert holding["reason"] == "safe_to_hold_for_price_plan"
    assert calls == []

    states["sensor.tank"].state = "44"
    released = asyncio.run(coordinator._async_update_data())
    assert released["block"] is False
    assert released["reason"] != "coordinator_error"
    assert calls == []


def test_storage_failure_cannot_publish_block_request(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass, entry, _ = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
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
        "custom_components.pumpsteer.hot_water.coordinator.optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.dt_util.utcnow",
        lambda: now,
    )

    async def broken_store(*args):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(coordinator._safety_store, "async_save", broken_store)
    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False
    assert data["reason"] == "coordinator_error"
    repeated = asyncio.run(coordinator._async_update_data())
    assert repeated["block"] is False
    assert repeated["reason"] == "coordinator_error"


def test_model_exception_releases_prior_block_request(monkeypatch):
    hass, entry, _ = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {"block": True}

    async def broken():
        raise RuntimeError("model failed")

    monkeypatch.setattr(coordinator, "_calculate", broken)
    data = asyncio.run(coordinator._async_update_data())
    assert data["block"] is False
    assert data["reason"] == "coordinator_error"


def test_temperature_sensor_change_discards_old_learning_and_locks_out():
    hass, entry, _ = _runtime({}, {"hot_water_temperature_entity": "sensor.old"})
    first = HotWaterCoordinator(hass, entry)
    first.safety.hold_since = 100.0
    asyncio.run(first._save_safety())
    hass.storage[first._thermal_store.key] = {
        "observations": [{"timestamp": 100, "temperature": 52}]
    }

    entry.options["hot_water_temperature_entity"] = "sensor.new"
    second = HotWaterCoordinator(hass, entry)
    asyncio.run(second.async_initialize())
    assert second.safety.hold_since is None
    assert second.safety.hold_lockout_until is not None
    assert second.thermal_model.as_dict()["observations"] == []


def test_restart_releases_active_requests_and_keeps_learning():
    hass, entry, _ = _runtime({}, {"hot_water_temperature_entity": "sensor.tank"})
    first = HotWaterCoordinator(hass, entry)
    first.safety.hold_since = datetime.now(timezone.utc).timestamp() - 300
    first.charge.intent = "precharge"
    first.charge.assist = True
    first.charge.self_start_history = [True, False]
    first.charge.start_delays = [15.0, float("nan")]
    asyncio.run(first._save_safety())

    second = HotWaterCoordinator(hass, entry)
    asyncio.run(second.async_initialize())
    assert second.safety.hold_since is None
    assert second.safety.hold_lockout_until is not None
    assert second.charge.intent is None
    assert second.charge.assist is False
    assert second.charge.self_start_history == [True, False]
    assert second.charge.start_delays == [15.0]
    assert second.charge.assist_planned is False


def test_corrupt_hold_timestamp_requires_recovery_lockout():
    hass, entry, _ = _runtime({}, {"hot_water_temperature_entity": "sensor.tank"})
    coordinator = HotWaterCoordinator(hass, entry)
    hass.storage[coordinator._safety_store.key] = {
        "source_entity": "sensor.tank",
        "supervisor": {"hold_since": float("nan")},
        "charge": {},
    }
    asyncio.run(coordinator.async_initialize())
    assert coordinator.safety.hold_since is None
    assert coordinator.safety.hold_lockout_until is not None


def test_nonfinite_persisted_model_values_are_discarded():
    thermal = DhwThermalModel()
    thermal.restore(
        {
            "observations": [
                {"timestamp": float("inf"), "temperature": 52},
                {"timestamp": 100, "temperature": float("nan")},
            ]
        }
    )
    assert thermal.observation_count == 0

    usage = DhwUsageModel()
    usage.restore(
        {
            "samples": [
                {
                    "timestamp": float("nan"),
                    "temperature": 52,
                    "day_type": "weekday",
                    "hour": 12,
                    "date_key": "2026-12-14",
                }
            ],
            "events": [
                {
                    "timestamp": 100,
                    "end_timestamp": float("inf"),
                    "drop_c": 2,
                    "day_type": "weekday",
                    "hour": 12,
                    "date_key": "2026-12-14",
                }
            ],
        }
    )
    assert usage.as_dict()["samples"] == []
    assert usage.as_dict()["events"] == []


def test_disabled_module_creates_no_models_or_background_runtime(monkeypatch):
    forwarded = []
    reloaded = []

    async def forward(entry, platforms):
        forwarded.append(tuple(platforms))

    async def unload(entry, platforms):
        return True

    async def reload(entry_id):
        reloaded.append(entry_id)

    async def sync_panel(*args, **kwargs):
        pass

    monkeypatch.setattr(pumpsteer, "_async_sync_panel", sync_panel)
    monkeypatch.setattr(
        pumpsteer, "async_setup_notifications", lambda *args: lambda: None
    )
    monkeypatch.setattr(pumpsteer, "create_relay_guard", lambda *args: None)
    monkeypatch.setattr(pumpsteer, "configured_relay_entity", lambda *args: "")
    hass = SimpleNamespace(
        data={},
        states=SimpleNamespace(get=lambda entity: None),
        storage={},
        config_entries=SimpleNamespace(
            async_forward_entry_setups=forward,
            async_unload_platforms=unload,
            async_reload=reload,
        ),
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={},
        options={},
        add_update_listener=lambda callback: lambda: None,
    )
    assert asyncio.run(pumpsteer.async_setup_entry(hass, entry)) is True
    assert "hot_water" not in hass.data["pumpsteer"]["one"]
    assert hass.storage == {}
    assert len(forwarded) == 1

    entry.options["hot_water_enabled"] = True
    asyncio.run(pumpsteer._async_options_updated(hass, entry))
    assert reloaded == []
    assert "hot_water" in hass.data["pumpsteer"]["one"]
    assert asyncio.run(pumpsteer.async_unload_entry(hass, entry)) is True


def test_enabled_module_has_separate_lifecycle_and_fails_open(monkeypatch):
    async def forward(entry, platforms):
        assert "hot_water" in hass.data["pumpsteer"][entry.entry_id]

    async def unload(entry, platforms):
        return True

    async def sync_panel(*args, **kwargs):
        pass

    monkeypatch.setattr(pumpsteer, "_async_sync_panel", sync_panel)
    monkeypatch.setattr(
        pumpsteer, "async_setup_notifications", lambda *args: lambda: None
    )
    monkeypatch.setattr(pumpsteer, "create_relay_guard", lambda *args: None)
    monkeypatch.setattr(pumpsteer, "configured_relay_entity", lambda *args: "")
    hass = SimpleNamespace(
        data={},
        states=SimpleNamespace(get=lambda entity: None),
        storage={},
        config_entries=SimpleNamespace(
            async_forward_entry_setups=forward,
            async_unload_platforms=unload,
        ),
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={},
        options={"hot_water_enabled": True},
        add_update_listener=lambda callback: lambda: None,
    )
    assert asyncio.run(pumpsteer.async_setup_entry(hass, entry)) is True
    coordinator = hass.data["pumpsteer"]["one"]["hot_water"]
    assert coordinator.data["block"] is False
    assert asyncio.run(pumpsteer.async_unload_entry(hass, entry)) is True
    assert hass.data["pumpsteer"] == {}


def test_dhw_option_changes_preserve_live_house_and_entity_registry_ids(monkeypatch):
    additions = {"sensor": [], "binary_sensor": []}
    reloads = []
    house = []

    class Guard:
        starts = 0
        stops = 0

        def async_start(self):
            self.starts += 1

        async def async_stop(self):
            self.stops += 1

    guard = Guard()

    async def forward(entry, platforms):
        house.append(PumpSteerSensor(hass, entry))
        house[0]._pi._integral = 3.25
        house[0]._brake_ramp = 0.4
        house[0]._preheat_ramp = 0.2
        house[0]._input_temperatures["sensor.room"] = 21.0
        for platform in additions:
            pumpsteer._register_hot_water_platform(
                hass,
                entry,
                platform,
                lambda entities, key=platform: additions[key].append(entities),
            )

    async def unload(entry, platforms):
        return True

    async def reload(entry_id):
        reloads.append(entry_id)

    async def sync_panel(*args, **kwargs):
        pass

    monkeypatch.setattr(pumpsteer, "_async_sync_panel", sync_panel)
    monkeypatch.setattr(
        pumpsteer, "async_setup_notifications", lambda *args: lambda: None
    )
    monkeypatch.setattr(pumpsteer, "create_relay_guard", lambda *args: guard)
    monkeypatch.setattr(pumpsteer, "configured_relay_entity", lambda *args: "")
    hass = SimpleNamespace(
        data={},
        states=SimpleNamespace(get=lambda entity: None),
        storage={},
        config_entries=SimpleNamespace(
            async_forward_entry_setups=forward,
            async_unload_platforms=unload,
            async_reload=reload,
        ),
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={},
        options={},
        add_update_listener=lambda callback: lambda: None,
    )
    asyncio.run(pumpsteer.async_setup_entry(hass, entry))
    original_house = house[0]
    original_pi = house[0]._pi
    original_thermal = house[0]._thermal_model
    original_inputs = house[0]._input_temperatures
    assert guard.starts == 1

    for key, value in (
        ("hot_water_enabled", True),
        ("hot_water_temperature_entity", "sensor.tank"),
        ("hot_water_production_entity", "binary_sensor.production"),
        ("hot_water_hygiene_entity", "binary_sensor.hygiene"),
    ):
        previous = (
            [entity for group in additions.values() for entity in group[-1]]
            if all(additions.values())
            else []
        )
        entry.options[key] = value
        asyncio.run(pumpsteer._async_options_updated(hass, entry))
        assert house == [original_house]
        assert house[0]._pi is original_pi
        assert house[0]._thermal_model is original_thermal
        assert house[0]._input_temperatures is original_inputs
        assert house[0]._pi._integral == 3.25
        assert house[0]._brake_ramp == 0.4
        assert house[0]._preheat_ramp == 0.2
        assert house[0]._input_temperatures["sensor.room"] == 21.0
        assert guard.starts == 1
        assert guard.stops == 0
        assert reloads == []
        assert all(entity.removed for entity in previous)
        assert len(additions["sensor"][-1]) == 4
        assert len(additions["binary_sensor"][-1]) == 3
        assert [entity._attr_unique_id for entity in additions["sensor"][-1]] == [
            entity._attr_unique_id for entity in additions["sensor"][0]
        ]

    previous = [entity for group in additions.values() for entity in group[-1]]
    entry.options["hot_water_enabled"] = False
    asyncio.run(pumpsteer._async_options_updated(hass, entry))
    assert all(entity.removed for entity in previous)
    assert "hot_water" not in hass.data["pumpsteer"]["one"]
    assert house == [original_house]
    assert original_pi._integral == 3.25
    assert reloads == []

    async def failed_start(*args):
        raise RuntimeError("DHW startup failed")

    monkeypatch.setattr(pumpsteer, "_async_start_hot_water", failed_start)
    entry.options["hot_water_enabled"] = True
    asyncio.run(pumpsteer._async_options_updated(hass, entry))
    assert "hot_water" not in hass.data["pumpsteer"]["one"]
    assert house == [original_house]
    assert original_pi._integral == 3.25
    assert guard.starts == 1
    assert reloads == []
    asyncio.run(pumpsteer.async_unload_entry(hass, entry))
    assert guard.stops == 1


def test_entities_publish_only_advisory_requests():
    hass, entry, _ = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {
        "block": True,
        "extra_hot_water": False,
        "safety_problem": False,
        "reason": "safe_to_hold_for_price_plan",
        "control_intent": "hold",
    }
    block, extra, safety = binary_entities(coordinator, entry)
    assert block.is_on is True
    assert extra.is_on is False
    assert safety.is_on is False
    assert block.extra_state_attributes["physical_state_confirmed"] is False
    assert block.entity_id == "binary_sensor.pumpsteer_dhw_block_requested"
    assert len(sensor_entities(coordinator, entry)) == 4


def test_interrupted_source_change_rejects_old_model_payloads():
    hass, entry, _ = _runtime({}, {"hot_water_temperature_entity": "sensor.old"})
    old = HotWaterCoordinator(hass, entry)
    now = datetime.now(timezone.utc)
    old.thermal_model.add_observation(now.timestamp(), 52.0)
    old.usage_model.add_observation(
        timestamp=now.timestamp(),
        temperature=52.0,
        local_datetime=now,
        heating_active=False,
    )
    asyncio.run(old.async_shutdown())
    entry.options["hot_water_temperature_entity"] = "sensor.new"
    new = HotWaterCoordinator(hass, entry)
    asyncio.run(new.async_initialize())
    asyncio.run(new._save_safety())
    restarted = HotWaterCoordinator(hass, entry)
    asyncio.run(restarted.async_initialize())
    assert restarted.thermal_model.observation_count == 0
    assert restarted.usage_model.as_dict()["samples"] == []


def test_unload_during_options_startup_prevents_late_publication(monkeypatch):
    async def scenario():
        hass, entry, _ = _runtime(
            {},
            {
                "hot_water_enabled": True,
                "hot_water_hygiene_entity": "binary_sensor.hygiene",
            },
        )
        started, resume = asyncio.Event(), asyncio.Event()

        async def pause(self):
            started.set()
            await resume.wait()

        async def sync(*args, **kwargs):
            pass

        async def unload(*args):
            return True

        monkeypatch.setattr(HotWaterCoordinator, "async_initialize", pause)
        monkeypatch.setattr(pumpsteer, "_async_sync_panel", sync)
        runtime = {
            "hot_water_transition_lock": asyncio.Lock(),
            "hot_water_options": (False, "", "", ""),
        }
        added = []
        runtime["hot_water_adders"] = {"sensor": added.extend}
        hass.data = {"pumpsteer": {entry.entry_id: runtime}}
        hass.config_entries = SimpleNamespace(async_unload_platforms=unload)
        startup = asyncio.create_task(pumpsteer._async_options_updated(hass, entry))
        await started.wait()
        coordinator = runtime["hot_water"]
        stop = asyncio.create_task(pumpsteer.async_unload_entry(hass, entry))
        await asyncio.sleep(0)
        resume.set()
        await startup
        assert await stop
        assert not added
        assert coordinator._hygiene_unsub is None

    asyncio.run(scenario())
