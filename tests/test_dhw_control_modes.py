"""WaterSteer control modes: block only (default) and block + extra hot water."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer.hot_water import coordinator as coordinator_module
from custom_components.pumpsteer.hot_water.config import validate_hot_water_options
from custom_components.pumpsteer.hot_water.const import (
    CONTROL_BLOCK_AND_EXTRA,
    CONTROL_BLOCK_ONLY,
    CONTROL_MODE,
    control_mode,
)
from custom_components.pumpsteer.hot_water.coordinator import HotWaterCoordinator
from custom_components.pumpsteer.hot_water.entities import sensor_entities
from custom_components.pumpsteer.hot_water.horizon_optimizer import HorizonDecision
from custom_components.pumpsteer.hot_water.thermal_model import ThermalEstimate
from custom_components.pumpsteer.panel_options import (
    configured_hot_water_options,
    normalize_hot_water_options,
)

_NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
_TRUSTED = ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10)


def _state(value, attributes=None, reported=None):
    return SimpleNamespace(
        state=value,
        attributes=attributes or {},
        last_reported=reported,
        last_updated=reported,
        last_changed=reported,
    )


def _coordinator(monkeypatch, options, *, intent="heat", reason=None):
    states = {
        "sensor.tank": _state("46", {"unit_of_measurement": "°C"}, _NOW),
        "sensor.price": _state("1", {"today": [1.0] * 24}),
    }
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get), storage={})
    entry = SimpleNamespace(
        entry_id="modes",
        data={},
        options={
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
            **options,
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = _NOW.timestamp() - 1
    monkeypatch.setattr(coordinator.thermal_model, "estimate", lambda *_: _TRUSTED)
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            intent, reason or "selected_price_window_active", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: None)
    return coordinator, states


def _run(monkeypatch, coordinator, when):
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: when)
    # Wall and monotonic clocks move together, so no clock change is seen.
    monkeypatch.setattr(coordinator_module, "monotonic", lambda: when.timestamp())

    async def update():
        return await coordinator._async_update_data()

    return asyncio.run(update())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, CONTROL_BLOCK_ONLY),
        ("", CONTROL_BLOCK_ONLY),
        ("unknown", CONTROL_BLOCK_ONLY),
        (CONTROL_BLOCK_ONLY, CONTROL_BLOCK_ONLY),
        (CONTROL_BLOCK_AND_EXTRA, CONTROL_BLOCK_AND_EXTRA),
    ],
)
def test_missing_or_unknown_mode_keeps_block_only(value, expected):
    assert control_mode({CONTROL_MODE: value}) == expected
    assert control_mode({}) == CONTROL_BLOCK_ONLY


def test_mode_is_validated_only_when_enabled():
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda _: None))
    assert validate_hot_water_options(hass, {CONTROL_MODE: "bad"}) == {}
    enabled = {"hot_water_enabled": True}
    assert validate_hot_water_options(hass, {**enabled, CONTROL_MODE: "bad"}) == {
        CONTROL_MODE: "invalid_control_mode"
    }
    for mode in (None, CONTROL_BLOCK_ONLY, CONTROL_BLOCK_AND_EXTRA):
        assert validate_hot_water_options(hass, {**enabled, CONTROL_MODE: mode}) == {}


def test_existing_installation_defaults_to_block_only_in_the_panel():
    old_entry = SimpleNamespace(data={}, options={"hot_water_enabled": True})
    values = configured_hot_water_options(old_entry)
    assert values[CONTROL_MODE] == CONTROL_BLOCK_ONLY
    assert normalize_hot_water_options(values)[0][CONTROL_MODE] == CONTROL_BLOCK_ONLY


def test_mode_change_restarts_the_module():
    entry = SimpleNamespace(data={"hot_water_enabled": True}, options={})
    before = pumpsteer._hot_water_options(entry)
    entry.options = {CONTROL_MODE: CONTROL_BLOCK_AND_EXTRA}
    assert pumpsteer._hot_water_options(entry) != before
    entry.options = {CONTROL_MODE: "unknown"}
    assert pumpsteer._hot_water_options(entry) == before


@pytest.mark.parametrize(
    ("mode", "assist_planned"),
    [(None, False), (CONTROL_BLOCK_ONLY, False), (CONTROL_BLOCK_AND_EXTRA, True)],
)
def test_only_block_and_extra_allows_price_planned_extra(
    monkeypatch, mode, assist_planned
):
    options = {} if mode is None else {CONTROL_MODE: mode}
    coordinator, _ = _coordinator(monkeypatch, options)
    assert coordinator.charge.assist_planned is assist_planned
    assert coordinator.control_mode == (mode or CONTROL_BLOCK_ONLY)


@pytest.mark.parametrize(
    ("mode", "extra"),
    [(CONTROL_BLOCK_ONLY, False), (CONTROL_BLOCK_AND_EXTRA, True)],
)
def test_planned_charge_without_self_start(monkeypatch, mode, extra):
    """The heat pump gets its learned start delay first, in both modes."""
    coordinator, _ = _coordinator(monkeypatch, {CONTROL_MODE: mode})
    first = _run(monkeypatch, coordinator, _NOW)
    assert (first["block"], first["extra_hot_water"]) == (False, False)
    assert first["control_intent"] == "heat"
    later = _run(monkeypatch, coordinator, _NOW + timedelta(minutes=31))
    assert later["block"] is False
    assert later["extra_hot_water"] is extra
    assert later["control_mode"] == mode
    assert coordinator.diagnostics["equipment"]["control_strategy"] == mode
    # No temperature rise was seen, so this charge counts as no self-start.
    assert coordinator.charge.self_start_history == [False]


@pytest.mark.parametrize("mode", [CONTROL_BLOCK_ONLY, CONTROL_BLOCK_AND_EXTRA])
def test_block_requests_are_identical_in_both_heat_pump_modes(monkeypatch, mode):
    coordinator, states = _coordinator(
        monkeypatch,
        {CONTROL_MODE: mode},
        intent="hold",
        reason="safe_to_hold_for_price_plan",
    )
    states["sensor.tank"] = _state("53", {"unit_of_measurement": "°C"}, _NOW)
    data = _run(monkeypatch, coordinator, _NOW)
    assert (data["block"], data["extra_hot_water"]) == (True, False)
    assert data["valid_until"] is not None


def test_status_sensor_reports_the_mode(monkeypatch):
    coordinator, _ = _coordinator(monkeypatch, {CONTROL_MODE: CONTROL_BLOCK_AND_EXTRA})
    coordinator.data = _run(monkeypatch, coordinator, _NOW)
    entry = SimpleNamespace(entry_id="modes")
    status = next(
        entity
        for entity in sensor_entities(coordinator, entry)
        if entity._key == "status"
    )
    assert status.extra_state_attributes["control_mode"] == CONTROL_BLOCK_AND_EXTRA
    assert status.extra_state_attributes["advisory_only"] is True
