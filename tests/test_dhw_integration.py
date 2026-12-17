"""Exercise the advisory module with Home Assistant boundaries stubbed."""

import asyncio
import math
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer import sensor as sensor_module
from custom_components.pumpsteer.hot_water import coordinator as coordinator_module
from custom_components.pumpsteer.hot_water.config import validate_hot_water_options
from custom_components.pumpsteer.hot_water.coordinator import (
    HotWaterCoordinator,
    _hygiene_status,
    _hygiene_status_reason,
    _production,
    _production_status,
    _temperature,
    _temperature_status,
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


# ── Input validation reasons (diagnostic only) ──────────────────────────────
# Verbatim copies of the validation before reason codes were added. The
# public helpers must keep returning exactly these values.

_REF_MAX_AGE = 2 * 3600


def _reference_temperature(state, now):
    if state is None or state.attributes.get("restored"):
        return None
    if state.attributes.get("unit_of_measurement") != "°C":
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or not 0.0 <= value <= 95.0:
        return None
    timestamps = (
        getattr(state, "last_changed", None),
        getattr(state, "last_updated", None),
        getattr(state, "last_reported", None),
    )
    if any(
        not isinstance(item, datetime) or item.utcoffset() is None
        for item in timestamps
    ):
        return None
    try:
        changed, updated, reported = (item.timestamp() for item in timestamps)
        age = now.timestamp() - changed
        report_age = now.timestamp() - reported
    except (TypeError, ValueError):
        return None
    if (
        not changed <= updated <= reported
        or age < 0
        or age > _REF_MAX_AGE
        or report_age < 0
        or report_age > _REF_MAX_AGE
    ):
        return None
    return value


def _reference_production(state, now):
    if state is None or state.attributes.get("restored"):
        return None
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return None
    age = now.timestamp() - reported.timestamp()
    if age < 0 or age > 2 * 3600:
        return None
    entity_id = getattr(state, "entity_id", "")
    unit = str(state.attributes.get("unit_of_measurement", "")).strip().lower()
    if state.state == "on":
        return True if not unit and not entity_id.startswith("sensor.") else None
    if state.state == "off":
        return False if not unit and not entity_id.startswith("sensor.") else None
    if entity_id and not entity_id.startswith("sensor."):
        return None
    if unit not in {"w", "kw"}:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value * (1000 if unit == "kw" else 1) > 50.0


def _reference_hygiene(state, now, configured):
    if not configured:
        return "unverified"
    if state is None or state.attributes.get("restored"):
        return "unknown"
    if state.state not in ("on", "off"):
        return "unknown"
    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return "unknown"
    age = now.timestamp() - reported.timestamp()
    if age < 0 or age > _REF_MAX_AGE:
        return "unknown"
    return "active" if state.state == "on" else "inactive"


_NOW = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)


def _input(value, attributes=None, *, changed=0, updated=0, reported=0, entity=""):
    def at(minutes):
        if minutes is None:
            return None
        if minutes == "naive":
            return datetime(2026, 12, 15, 12)
        return _NOW - timedelta(minutes=minutes)

    return SimpleNamespace(
        entity_id=entity,
        state=value,
        attributes=attributes or {},
        last_changed=at(changed),
        last_updated=at(updated),
        last_reported=at(reported),
    )


_C = {"unit_of_measurement": "°C"}
TEMPERATURE_CASES = [
    (None, "unavailable"),
    (_input("50", {**_C, "restored": True}), "restored"),
    (_input("unavailable", _C), "unavailable"),
    (_input("unknown", {}), "unavailable"),
    (_input("50", {"unit_of_measurement": "°F"}), "invalid_unit"),
    (_input("50", {}), "invalid_unit"),
    (_input("warm", _C), "invalid_value"),
    (_input("nan", _C), "invalid_value"),
    (_input("inf", _C), "invalid_value"),
    (_input("96", _C), "out_of_range"),
    (_input("-1", _C), "out_of_range"),
    (_input("50", _C, changed=None), "missing_timestamp"),
    (_input("50", _C, reported="naive"), "missing_timestamp"),
    (_input("50", _C, changed=10, updated=20, reported=0), "invalid_timestamp"),
    (_input("50", _C, changed=-5, updated=-5, reported=-5), "invalid_timestamp"),
    (_input("50", _C, changed=121, updated=0, reported=0), "stale_changed"),
    (_input("50", _C, changed=130, updated=125, reported=121), "stale_changed"),
    (_input("50", _C, changed=60, updated=60, reported=60), "ok"),
    (_input("0", _C), "ok"),
    (_input("95", _C), "ok"),
]


@pytest.mark.parametrize(("state", "reason"), TEMPERATURE_CASES)
def test_temperature_reason_never_changes_validation(state, reason):
    value, found = _temperature_status(state, _NOW)
    assert found == reason
    assert value == _temperature(state, _NOW) == _reference_temperature(state, _NOW)
    assert (value is None) is (reason != "ok")


def test_temperature_stale_report_reason():
    state = _input("50", _C, changed=0, updated=0, reported=0)
    state.last_changed = state.last_updated = _NOW - timedelta(minutes=30)
    state.last_reported = _NOW - timedelta(minutes=30)
    assert _temperature_status(state, _NOW + timedelta(hours=1, minutes=31)) == (
        None,
        "stale_changed",
    )
    # A report that is older than its change cannot occur; the order check wins.
    state.last_reported = _NOW - timedelta(hours=3)
    assert _temperature_status(state, _NOW)[1] == "invalid_timestamp"


_W = {"unit_of_measurement": "W"}
PRODUCTION_CASES = [
    (None, "unavailable"),
    (_input("900", {**_W, "restored": True}, entity="sensor.p"), "restored"),
    (_input("900", _W, reported=None, entity="sensor.p"), "missing_timestamp"),
    (_input("900", _W, reported=-5, entity="sensor.p"), "invalid_timestamp"),
    (_input("900", _W, reported=121, entity="sensor.p"), "stale"),
    (_input("on", {}, entity="binary_sensor.p"), "ok"),
    (_input("off", {}, entity="switch.p"), "ok"),
    (_input("on", _W, entity="binary_sensor.p"), "invalid_unit"),
    (_input("on", {}, entity="sensor.p"), "invalid_domain"),
    (_input("unavailable", {}, entity="binary_sensor.p"), "unavailable"),
    (_input("unknown", _W, entity="sensor.p"), "unavailable"),
    (_input("idle", {}, entity="binary_sensor.p"), "invalid_value"),
    (_input("900", {"unit_of_measurement": "%"}, entity="sensor.p"), "invalid_unit"),
    (_input("lots", _W, entity="sensor.p"), "invalid_value"),
    (_input("nan", _W, entity="sensor.p"), "invalid_value"),
    (_input("900", _W, entity="sensor.p"), "ok"),
    (_input("0.04", {"unit_of_measurement": "kW"}, entity="sensor.p"), "ok"),
    (_input("900", _W), "ok"),
]


@pytest.mark.parametrize(("state", "reason"), PRODUCTION_CASES)
def test_production_reason_never_changes_validation(state, reason):
    value, found = _production_status(state, _NOW)
    assert found == reason
    assert value == _production(state, _NOW) == _reference_production(state, _NOW)
    assert (value is None) is (reason != "ok")


HYGIENE_CASES = [
    (None, False, "unverified", "not_configured"),
    (None, True, "unknown", "unavailable"),
    (_input("on", {"restored": True}), True, "unknown", "restored"),
    (_input("unavailable", {}), True, "unknown", "unavailable"),
    (_input("busy", {}), True, "unknown", "invalid_value"),
    (_input("on", {}, reported=None), True, "unknown", "missing_timestamp"),
    (_input("on", {}, reported=-5), True, "unknown", "invalid_timestamp"),
    (_input("off", {}, reported=121), True, "unknown", "stale"),
    (_input("on", {}), True, "active", "ok"),
    (_input("off", {}), True, "inactive", "ok"),
]


@pytest.mark.parametrize(("state", "configured", "status", "reason"), HYGIENE_CASES)
def test_hygiene_reason_never_changes_status(state, configured, status, reason):
    assert _hygiene_status_reason(state, _NOW, configured) == (status, reason)
    assert _hygiene_status(state, _NOW, configured) == status
    assert _reference_hygiene(state, _NOW, configured) == status


def test_status_sensor_keeps_price_reason_and_adds_planner_reason(monkeypatch):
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
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.dt_util.utcnow",
        lambda: now,
    )
    asyncio.run(coordinator.async_initialize())
    first = asyncio.run(coordinator._async_update_data())
    coordinator.data = first
    status = next(e for e in sensor_entities(coordinator, entry) if e._key == "status")
    attributes = status.extra_state_attributes
    assert attributes["price_reason"] == first["price_reason"] == "valid"
    assert attributes["price_plan_reason"] == first["price_plan_reason"]
    assert attributes["price_plan_reason"] == "autonomy_confidence_below_minimum"
    # Identical input gives identical attributes, so no extra recorder rows.
    coordinator.data = asyncio.run(coordinator._async_update_data())
    assert status.extra_state_attributes == attributes
    coordinator.revoke("test")
    assert status.extra_state_attributes["price_plan_reason"] is None
    assert status.extra_state_attributes["price_reason"] == "test"


def test_stale_reported_is_unreachable_with_the_current_rules():
    # The order check requires changed <= reported, so a report can never be
    # older than the change. Documented, not changed.
    limit = timedelta(hours=2)
    offsets = [timedelta(0), timedelta(minutes=1), limit, limit + timedelta(seconds=1)]
    offsets += [timedelta(hours=3), -timedelta(minutes=1)]
    seen = set()
    for changed in offsets:
        for updated in offsets:
            for reported in offsets:
                state = _input("50", _C, changed=0, updated=0, reported=0)
                state.last_changed = _NOW - changed
                state.last_updated = _NOW - updated
                state.last_reported = _NOW - reported
                seen.add(_temperature_status(state, _NOW)[1])
    assert "stale_reported" not in seen
    assert {"ok", "stale_changed", "invalid_timestamp"} <= seen


_STAGE5_ATTRIBUTES = {
    "status": ("decision_stage", "production_active"),
    "confidence": (
        "heating_rate_c_per_hour",
        "passive_loss_c_per_hour",
        "loss_model",
        "passive_hours",
        "passive_segment_count",
        "heating_segment_count",
        "validation_error_c",
        "usage_confidence",
    ),
    "remaining": ("margin_source", "margin_reason", "usage_adjusted"),
}


def _sensors(coordinator, entry):
    return {e._key: e for e in sensor_entities(coordinator, entry)}


def _attribute_coordinator(monkeypatch, states, options):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    hass, entry, _ = _runtime(states, options)
    coordinator = HotWaterCoordinator(hass, entry)
    monkeypatch.setattr(
        "custom_components.pumpsteer.hot_water.coordinator.dt_util.utcnow",
        lambda: now,
    )
    asyncio.run(coordinator.async_initialize())
    return coordinator, entry


def test_stage1_sensor_attributes_reuse_this_cycle_and_clear_on_fallback(
    monkeypatch,
):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    coordinator, entry = _attribute_coordinator(
        monkeypatch,
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
        },
    )
    estimate = ThermalEstimate(
        0.5512, 6.04, None, None, 40, 60, 300, 40.0, 5, 3,
        passive_hours=9.64, loss_model="newton", validation_error_c=0.4567,
        passive_loss_c_per_hour=0.4234,
    )  # fmt: skip
    monkeypatch.setattr(coordinator.thermal_model, "estimate", lambda *_: estimate)
    coordinator.data = asyncio.run(coordinator._async_update_data())
    sensors = _sensors(coordinator, entry)
    status = sensors["status"].extra_state_attributes
    confidence = sensors["confidence"].extra_state_attributes
    remaining = sensors["remaining"].extra_state_attributes
    assert status["decision_stage"] == coordinator.diagnostics["decision_stage"]
    # No production source: unknown stays None, never False.
    assert status["production_active"] is None
    assert confidence["heating_rate_c_per_hour"] == 6.0
    # The learned passive loss, not the effective standby loss (0.5512).
    assert confidence["passive_loss_c_per_hour"] == 0.42
    assert confidence["loss_model"] == "newton"
    assert confidence["passive_hours"] == 9.6
    assert confidence["passive_segment_count"] == 5
    assert confidence["heating_segment_count"] == 3
    assert confidence["validation_error_c"] == 0.46
    assert (
        confidence["usage_confidence"] == coordinator.diagnostics["usage"]["confidence"]
    )
    margin = coordinator.diagnostics["margin"]
    assert remaining["margin_source"] == margin["source"]
    assert remaining["margin_reason"] == margin["reason"]
    assert remaining["usage_adjusted"] is margin["usage_adjusted"]
    # Existing attributes are kept unchanged.
    assert confidence["meaning"] == "model confidence, not measured forecast accuracy"
    assert remaining["basis"] == "estimated"
    for key in ("reason", "price_reason", "price_plan_reason", "advisory_only"):
        assert key in status
    # Timestamps, ages, generation and the trace stay in the WebSocket answer.
    every = {**status, **confidence, **remaining}
    for key in ("generation", "trace", "report_age_seconds", "decision_timestamp"):
        assert key not in every
    # Identical inputs give identical attributes.
    before = {key: entity.extra_state_attributes for key, entity in sensors.items()}
    coordinator.data = asyncio.run(coordinator._async_update_data())
    after = {key: entity.extra_state_attributes for key, entity in sensors.items()}
    assert before == after
    for path in ("revoke", "expiry"):
        if path == "revoke":
            coordinator.revoke("test")
        else:
            coordinator.data = coordinator._finalize(
                coordinator_module._fallback("decision_expired")
            )
        for key, names in _STAGE5_ATTRIBUTES.items():
            attributes = sensors[key].extra_state_attributes
            for name in names:
                if name == "decision_stage":
                    assert attributes[name] == "finalize"
                else:
                    assert attributes[name] is None, (path, name)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("on", True), ("off", False), ("unavailable", None), ("idle", None)],
)
def test_production_active_attribute_keeps_unknown_as_none(
    monkeypatch, value, expected
):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
        "binary_sensor.dhw": _state(value, {}, now),
    }
    coordinator, entry = _attribute_coordinator(
        monkeypatch,
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
            "hot_water_production_entity": "binary_sensor.dhw",
        },
    )
    coordinator.data = asyncio.run(coordinator._async_update_data())
    status = _sensors(coordinator, entry)["status"].extra_state_attributes
    assert status["production_active"] is expected


def test_entity_rounding_keeps_unknown_values_as_none():
    from custom_components.pumpsteer.hot_water.entities import (
        _count,
        _round,
        _tristate,
    )

    assert _round(None, 1) is None and _round(float("nan"), 2) is None
    assert _round(True, 1) is None and _round(0, 1) == 0.0
    assert _count(None) is None and _count(True) is None and _count(0) == 0
    assert _tristate(None) is None and _tristate(0) is None
    assert _tristate(False) is False


@pytest.mark.parametrize(("state", "reason"), PRODUCTION_CASES)
def test_change_driven_production_only_skips_the_report_age_limit(state, reason):
    found = _production_status(state, _NOW, change_driven=True)
    if reason == "stale":
        assert found == (True, "ok")
    else:
        assert found == _production_status(state, _NOW)


def test_unchanged_production_state_is_accepted_only_in_change_driven_mode():
    idle = _input("off", {}, reported=5 * 60, entity="binary_sensor.p")
    assert _production_status(idle, _NOW) == (None, "stale")
    assert _production_status(idle, _NOW, change_driven=True) == (False, "ok")
    for state, reason in (
        (_input("off", {"restored": True}, reported=300), "restored"),
        (_input("unavailable", {}, reported=300, entity="binary_sensor.p"), None),
        (_input("unknown", _W, reported=300, entity="sensor.p"), None),
    ):
        expected = reason or "unavailable"
        assert _production_status(state, _NOW, change_driven=True) == (None, expected)


def test_switching_production_reporting_mode(monkeypatch):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    idle = _state("0", {"unit_of_measurement": "W"}, now - timedelta(hours=5))
    idle.entity_id = "sensor.dhw_power"
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, now),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
        "sensor.dhw_power": idle,
    }
    options = {
        "hot_water_temperature_entity": "sensor.tank",
        "hot_water_production_entity": "sensor.dhw_power",
        "electricity_price_entity": "sensor.price",
    }
    hass, entry, _ = _runtime(states, options)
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

    def run():
        data = asyncio.run(coordinator._async_update_data())
        diagnostics = coordinator.diagnostics
        return (
            data["reason"],
            diagnostics["inputs"]["production"]["reporting_mode"],
            diagnostics["limits"]["production_report_max_age_seconds"],
        )

    periodic = ("production_signal_unavailable", "periodic", 7200.0)
    assert run() == periodic
    entry.options = {**options, "hot_water_production_change_driven": True}
    reason, mode, limit = run()
    assert reason != "production_signal_unavailable"
    assert (mode, limit) == ("change_driven", None)
    entry.options = {**options, "hot_water_production_change_driven": False}
    assert run() == periodic


def test_production_reporting_mode_defaults_to_periodic():
    from custom_components.pumpsteer.panel_options import (
        configured_hot_water_options,
        normalize_hot_water_options,
    )

    key = "hot_water_production_change_driven"
    old_entry = SimpleNamespace(data={}, options={"hot_water_enabled": True})
    values = configured_hot_water_options(old_entry)
    assert values[key] is False
    assert normalize_hot_water_options(values)[0][key] is False
    assert normalize_hot_water_options({**values, key: "on"})[1] == {
        key: "invalid_boolean"
    }


def _run_cycles_without_shutdown(monkeypatch, hours):
    """Run normal cycles, then drop the coordinator like a Home Assistant stop.

    Home Assistant does not unload config entries when it stops, so
    ``async_shutdown`` never runs and only periodic saves reach storage.
    """
    start = datetime(2026, 12, 16, 6, tzinfo=timezone.utc)
    clock = {"now": start, "monotonic": 1000.0}
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: clock["now"])
    monkeypatch.setattr(coordinator_module, "monotonic", lambda: clock["monotonic"])
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, start),
        "sensor.price": _state("1", {"today": [1.0 + (i % 5) for i in range(24)]}),
    }
    hass, entry, _ = _runtime(
        states,
        {
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    asyncio.run(coordinator.async_initialize())
    temperature = 52.0
    for step in range(int(hours * 3600 / 300)):
        clock["now"] = start + timedelta(seconds=300 * step)
        clock["monotonic"] = 1000.0 + 300 * step
        temperature = temperature - 0.03 if temperature > 48 else 55.0
        states["sensor.tank"] = _state(
            f"{temperature:.1f}", {"unit_of_measurement": "°C"}, clock["now"]
        )
        asyncio.run(coordinator._async_update_data())
    clock["now"] += timedelta(minutes=5)
    clock["monotonic"] += 300
    states["sensor.tank"] = _state(
        f"{temperature:.1f}", {"unit_of_measurement": "°C"}, clock["now"]
    )
    return hass, entry, coordinator


def test_restart_without_shutdown_keeps_learning_and_safety(monkeypatch):
    hass, entry, first = _run_cycles_without_shutdown(monkeypatch, hours=14)
    assert first.thermal_model.observation_count > 100
    assert first.safety.hold_lockout_until is None
    assert first._safety_store.key in hass.storage

    second = HotWaterCoordinator(hass, entry)
    asyncio.run(second.async_initialize())
    saved = hass.storage[first._thermal_store.key]["observations"]
    assert second.thermal_model.observation_count == len(saved) > 100
    samples = hass.storage[first._usage_store.key]["samples"]
    assert samples and second.usage_model.as_dict()["samples"] == samples
    assert second.safety.hold_lockout_until is None


def test_missing_safety_store_keeps_learning_but_locks_out(monkeypatch):
    # Installations whose safety store was never written before this fix.
    hass, entry, first = _run_cycles_without_shutdown(monkeypatch, hours=3)
    del hass.storage[first._safety_store.key]
    saved = len(hass.storage[first._thermal_store.key]["observations"])

    second = HotWaterCoordinator(hass, entry)
    asyncio.run(second.async_initialize())
    lockout = second.safety.hold_lockout_until
    assert lockout is not None
    assert second.thermal_model.observation_count == saved > 0
    asyncio.run(second._async_update_data())
    stored = hass.storage[second._safety_store.key]
    assert stored["supervisor"]["hold_lockout_until"] == lockout

    # The conservative lockout survives the next restart without shutdown.
    third = HotWaterCoordinator(hass, entry)
    asyncio.run(third.async_initialize())
    assert third.safety.hold_lockout_until == lockout
    assert third.thermal_model.observation_count >= saved
