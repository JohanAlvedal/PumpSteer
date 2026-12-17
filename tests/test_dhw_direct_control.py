"""WaterSteer direct ON/OFF control for plain electric water heaters."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer.hot_water import coordinator as coordinator_module
from custom_components.pumpsteer.hot_water.const import (
    CONTROL_BLOCK_ONLY,
    CONTROL_DIRECT,
    CONTROL_MODE,
)
from custom_components.pumpsteer.hot_water.coordinator import (
    HotWaterCoordinator,
    _fallback,
)
from custom_components.pumpsteer.hot_water.decision import (
    ControlOutput,
    ExplanationContext,
    apply_direct_control,
    direct_heating_requested,
)
from custom_components.pumpsteer.hot_water.entities import binary_entities
from custom_components.pumpsteer.hot_water.horizon_optimizer import HorizonDecision
from custom_components.pumpsteer.hot_water.safety import (
    MAX_CHARGE_HOURS,
    THERMOSTAT_IDLE_MINUTES,
    ChargeController,
)
from custom_components.pumpsteer.hot_water.thermal_model import ThermalEstimate

_NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
_TRUSTED = ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10)
_TARGETS = {"heat": 52.5, "precharge": 55.0}


def _state(value, attributes=None, reported=None, entity_id=None):
    return SimpleNamespace(
        entity_id=entity_id,
        state=value,
        attributes=attributes or {},
        last_reported=reported,
        last_updated=reported,
        last_changed=reported,
    )


def _tank(value):
    return _state(value, {"unit_of_measurement": "°C"}, _NOW, "sensor.tank")


def _coordinator(monkeypatch, options=None, *, tank="46", intent="hold", reason=None):
    states = {
        "sensor.tank": _tank(tank),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get), storage={})
    entry = SimpleNamespace(
        entry_id="direct",
        data={},
        options={
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
            CONTROL_MODE: CONTROL_DIRECT,
            **(options or {}),
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = _NOW.timestamp() - 1
    monkeypatch.setattr(coordinator.thermal_model, "estimate", lambda *_: _TRUSTED)
    decision = {"intent": intent, "reason": reason or "safe_to_hold_for_price_plan"}
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            decision["intent"], decision["reason"], 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    return coordinator, states, decision


def _run(monkeypatch, coordinator, when=_NOW):
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: when)
    monkeypatch.setattr(coordinator_module, "monotonic", lambda: when.timestamp())

    async def update():
        return await coordinator._async_update_data()

    return asyncio.run(update())


# ── decision mapping ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("intent", "reason", "temperature", "heating"),
    [
        ("force_heat", "absolute_minimum_requires_immediate_heat", 38.0, True),
        ("heat", "comfort_recovery_requires_heat", 44.0, True),
        ("heat", "selected_price_window_active", 46.0, True),
        ("heat", "finishing_planned_charge", 51.0, True),
        ("precharge", "planned_precharge_window_active", 51.0, True),
        ("boost", "normal_precharge_cannot_safely_bridge_peak", 51.0, True),
        ("normal", "no_optimized_action_required", 47.0, True),
        ("normal", "no_optimized_action_required", 50.0, False),
        ("normal", "deficit_too_small_to_start_charge", 52.0, False),
        ("normal", "precharge_target_already_satisfied", 56.0, False),
        ("hold", "safe_to_hold_for_price_plan", 47.0, False),
        ("hold", "normal_target_satisfied", 53.0, False),
        # Fail-open, guard and limit reasons keep the thermostat in charge.
        ("normal", "insufficient_confidence", 53.0, True),
        ("normal", "invalid_price_data", 53.0, True),
        ("normal", "hygiene_program_active", 53.0, True),
        ("normal", "hygiene_signal_unavailable", 53.0, True),
        ("normal", "production_signal_unavailable", 53.0, True),
        ("normal", "startup_verification", 53.0, True),
        ("normal", "max_hold_duration_reached", 53.0, True),
        ("normal", "hold_lockout_after_max_hold_duration", 53.0, True),
        ("normal", "shadow_simulation_predicts_comfort_breach", 53.0, True),
        ("normal", "fail_open_missing_temperature", None, True),
        ("normal", "no_optimized_action_required", None, True),
        ("normal", "some_future_reason", 60.0, True),
    ],
)
def test_direct_heating_is_an_active_decision(intent, reason, temperature, heating):
    assert (
        direct_heating_requested(
            intent=intent, reason=reason, temperature=temperature, normal_target=50.0
        )
        is heating
    )


def test_direct_output_never_blocks_or_requests_extra():
    output = ControlOutput("force_heat", True, True, "protecting", "x", "r", ())
    context = ExplanationContext(38.0, 40.0, 45.0, 50.0)
    direct = apply_direct_control(output, context=context)
    assert (direct.block, direct.extra_hot_water, direct.heating_requested) == (
        False,
        False,
        True,
    )
    assert "extra hot water" not in direct.explanation


# ── coordinator ───────────────────────────────────────────────────────────


def test_hold_turns_the_heater_off_with_a_lease(monkeypatch):
    coordinator, _, _ = _coordinator(monkeypatch)
    data = _run(monkeypatch, coordinator)
    assert data["heating_requested"] is False
    assert (data["block"], data["extra_hot_water"]) == (False, False)
    assert data["valid_until"] is not None
    assert data["control_mode"] == CONTROL_DIRECT
    assert coordinator.diagnostics["output"]["requested"]["kind"] == "heating_off"


def test_planned_charge_turns_the_heater_on(monkeypatch):
    coordinator, _, _ = _coordinator(
        monkeypatch, intent="heat", reason="selected_price_window_active"
    )
    data = _run(monkeypatch, coordinator)
    assert data["heating_requested"] is True
    assert (data["block"], data["extra_hot_water"]) == (False, False)
    # ON is the safe state, so it needs no lease.
    assert data["valid_until"] is None
    assert coordinator.diagnostics["output"]["requested"]["heating_requested"] is True


def test_tank_at_normal_target_rests(monkeypatch):
    coordinator, _, _ = _coordinator(
        monkeypatch, tank="51", intent="normal", reason="no_optimized_action_required"
    )
    data = _run(monkeypatch, coordinator)
    assert data["heating_requested"] is False


@pytest.mark.parametrize("value", ["unavailable", "unknown", "nan"])
def test_invalid_temperature_hands_back_to_the_thermostat(monkeypatch, value):
    coordinator, states, _ = _coordinator(monkeypatch)
    states["sensor.tank"] = _tank(value)
    data = _run(monkeypatch, coordinator)
    assert data["heating_requested"] is True
    assert data["block"] is False
    assert "thermostat" in data["explanation"]


def test_active_hygiene_program_keeps_heating_on(monkeypatch):
    coordinator, states, _ = _coordinator(
        monkeypatch, {"hot_water_hygiene_entity": "binary_sensor.hygiene"}, tank="53"
    )
    states["binary_sensor.hygiene"] = _state("on", {}, _NOW, "binary_sensor.hygiene")
    data = _run(monkeypatch, coordinator)
    assert data["reason"] == "hygiene_program_active"
    assert data["heating_requested"] is True


@pytest.mark.parametrize(
    ("mode", "intent", "block", "heating"),
    [
        (CONTROL_BLOCK_ONLY, "normal", False, None),
        (CONTROL_DIRECT, "hold", False, False),
    ],
)
def test_observed_power_does_not_cancel_a_direct_hold(
    monkeypatch, mode, intent, block, heating
):
    coordinator, states, _ = _coordinator(
        monkeypatch,
        {CONTROL_MODE: mode, "hot_water_production_entity": "sensor.heater_power"},
        tank="47",
    )
    states["sensor.heater_power"] = _state(
        "2000", {"unit_of_measurement": "W"}, _NOW, "sensor.heater_power"
    )
    data = _run(monkeypatch, coordinator)
    assert data["control_intent"] == intent
    assert data["block"] is block
    assert data["heating_requested"] is heating


def test_every_fallback_expiry_and_revoke_requests_heating(monkeypatch):
    coordinator, _, _ = _coordinator(monkeypatch)
    off = _run(monkeypatch, coordinator)
    assert off["heating_requested"] is False

    async def expire_and_revoke():
        coordinator.data = off
        coordinator._expire_request(coordinator._expiry_generation)
        expired = coordinator.data
        coordinator.revoke("module_reloading", stop=True)
        return expired, coordinator.data

    expired, revoked = asyncio.run(expire_and_revoke())
    for data in (expired, revoked):
        assert data["heating_requested"] is True
        assert (data["block"], data["extra_hot_water"]) == (False, False)
        assert data["valid_until"] is None
    assert expired["reason"] == "decision_expired"
    assert (
        coordinator._direct_defaults(_fallback("coordinator_error"))[
            "heating_requested"
        ]
        is True
    )


def test_absolute_hold_limit_releases_the_heater(monkeypatch):
    coordinator, _, _ = _coordinator(monkeypatch)
    _run(monkeypatch, coordinator)
    coordinator.safety.hold_since = _NOW.timestamp() - 12 * 3600 - 60
    data = _run(monkeypatch, coordinator, _NOW + timedelta(seconds=30))
    assert data["heating_requested"] is True


def test_heat_pump_modes_publish_no_heating_request(monkeypatch):
    coordinator, _, _ = _coordinator(monkeypatch, {CONTROL_MODE: CONTROL_BLOCK_ONLY})
    data = _run(monkeypatch, coordinator)
    assert data["block"] is True
    assert data["heating_requested"] is None
    assert coordinator._direct_defaults(_fallback("x")).get("heating_requested") is None


# ── entities ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("mode", "created"),
    [(None, False), (CONTROL_BLOCK_ONLY, False), (CONTROL_DIRECT, True)],
)
def test_heating_entity_only_exists_in_direct_mode(mode, created):
    coordinator = SimpleNamespace(control_mode=mode, data=None)
    keys = [
        entity._key
        for entity in binary_entities(coordinator, SimpleNamespace(entry_id="e"))
    ]
    assert keys[:3] == ["block_requested", "extra_requested", "safety"]
    assert ("heating_requested" in keys) is created


def test_heating_entity_is_on_unless_explicitly_off():
    coordinator = SimpleNamespace(control_mode=CONTROL_DIRECT, data=None)
    entity = binary_entities(coordinator, SimpleNamespace(entry_id="e"))[-1]
    assert entity.entity_id == "binary_sensor.pumpsteer_dhw_heating_requested"
    assert entity.is_on is True
    coordinator.data = {"heating_requested": True}
    assert entity.is_on is True
    coordinator.data = {"heating_requested": False}
    assert entity.is_on is False
    attributes = entity.extra_state_attributes
    assert attributes["fail_safe_state"] == "on"
    assert attributes["advisory_only"] is True
    assert attributes["physical_state_confirmed"] is False


def test_leaving_direct_mode_removes_the_stale_entity(monkeypatch):
    removed = []
    registry = SimpleNamespace(
        async_get_entity_id=lambda domain, platform, unique_id: (
            "binary_sensor.pumpsteer_dhw_heating_requested"
            if unique_id == "e_dhw_heating_requested"
            else None
        ),
        async_remove=removed.append,
    )
    from homeassistant.helpers import entity_registry

    monkeypatch.setattr(entity_registry, "async_get", lambda hass: registry)
    entry = SimpleNamespace(entry_id="e")
    pumpsteer._remove_unused_heating_entity(None, entry, CONTROL_DIRECT)
    assert removed == []
    pumpsteer._remove_unused_heating_entity(None, entry, CONTROL_BLOCK_ONLY)
    assert removed == ["binary_sensor.pumpsteer_dhw_heating_requested"]


# ── charge supervision of a switched heater ──────────────────────────────


def _direct_charge():
    charge = ChargeController()
    charge.direct = True
    charge.assist_planned = False
    return charge


def _step(charge, minutes, temperature, producing, intent="heat"):
    return charge.evaluate(
        now=minutes * 60.0,
        intent=intent,
        reason="selected_price_window_active",
        temperature=temperature,
        target_for=_TARGETS,
        producing=producing,
    )


def test_missing_temperature_rise_alone_never_ends_a_direct_charge():
    charge = _direct_charge()
    for minute in range(0, int(MAX_CHARGE_HOURS * 60), 5):
        result = _step(charge, minute, 46.0, None, intent="hold" if minute else "heat")
        assert result.intent == "heat"
        assert result.assist is False
    assert charge.self_start_history == []
    assert charge.given_up is False
    result = _step(charge, MAX_CHARGE_HOURS * 60 + 1, 46.0, None, intent="hold")
    assert result.intent == "hold"


def test_observed_zero_power_means_the_thermostat_is_satisfied():
    charge = _direct_charge()
    _step(charge, 0, 48.0, True)
    assert _step(charge, 5, 49.0, False, intent="hold").intent == "heat"
    still = _step(charge, 5 + THERMOSTAT_IDLE_MINUTES - 1, 49.0, False, intent="hold")
    assert still.intent == "heat"
    done = _step(charge, 5 + THERMOSTAT_IDLE_MINUTES, 49.0, False, intent="hold")
    assert done.intent == "hold"
    assert charge.intent is None


def test_power_returning_resets_the_idle_timer():
    charge = _direct_charge()
    _step(charge, 0, 48.0, False)
    _step(charge, 10, 48.0, True)
    assert charge.power_idle_since is None
    _step(charge, 11, 48.5, False)
    assert _step(charge, 25, 48.5, False, intent="hold").intent == "heat"


def test_direct_start_delays_are_kept_apart_from_the_heat_pump():
    charge = _direct_charge()
    charge.start_delays = [20.0, 25.0]
    assert charge.start_delay_minutes == 0.0
    _step(charge, 0, 46.0, False)
    _step(charge, 2, 46.0, True)
    assert charge.direct_start_delays == [2.0]
    assert charge.start_delays == [20.0, 25.0]
    assert charge.start_delay_minutes == 2.0
    charge.direct = False
    assert charge.start_delay_minutes == 25.0


def test_direct_charge_state_survives_restart_and_old_storage():
    charge = _direct_charge()
    _step(charge, 0, 46.0, False)
    _step(charge, 3, 46.0, True)
    _step(charge, 4, 46.5, False)
    restored = ChargeController()
    restored.restore(charge.as_dict())
    assert restored.direct_start_delays == [3.0]
    assert restored.power_idle_since == 240.0
    old = {key: value for key, value in charge.as_dict().items()}
    old.pop("direct_start_delays")
    old.pop("power_idle_since")
    legacy = ChargeController()
    legacy.restore(old)
    assert legacy.direct_start_delays == []
    assert legacy.power_idle_since is None
    legacy.restore({"direct_start_delays": [1, "x", True, -1, 500, 4.5]})
    assert legacy.direct_start_delays == [1.0, 4.5]
