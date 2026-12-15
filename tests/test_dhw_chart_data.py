"""Chart data for the hot water panel must be observational only."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from custom_components.pumpsteer.hot_water import coordinator as coordinator_module
from custom_components.pumpsteer.hot_water.chart import (
    build_plan_snapshot,
    plan_payload,
)
from custom_components.pumpsteer.hot_water.const import PRODUCTION_ACTIVE_THRESHOLD_W
from custom_components.pumpsteer.hot_water.coordinator import (
    _THRESHOLDS,
    HotWaterCoordinator,
    _production,
)
from custom_components.pumpsteer.hot_water.horizon_optimizer import HorizonDecision
from custom_components.pumpsteer.hot_water.price_planner import PricePlan, PriceSlot
from custom_components.pumpsteer.hot_water.shadow_planner import TankModel, simulate
from custom_components.pumpsteer.hot_water.thermal_model import ThermalEstimate

NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)


@dataclass
class Bucket:
    start: datetime
    expected_drop_c: float


TANK = TankModel(
    loss_c_per_hour=lambda t: 0.02 * (t - 20),
    heating_rate_c_per_hour=8.0,
    comfort_minimum=45.0,
    start_below=47.5,
    stop_at=50.0,
    start_delay_hours=0.25,
)


def _slots(prices, minutes=60, start=NOW):
    return [
        PriceSlot(
            start + timedelta(minutes=minutes * i),
            start + timedelta(minutes=minutes * (i + 1)),
            price,
        )
        for i, price in enumerate(prices)
    ]


@pytest.mark.parametrize("minutes", [15, 60])
def test_trace_does_not_change_simulation(minutes):
    count = 24 * 60 // minutes
    prices = _slots([3.0 if i % 7 < 3 else 0.5 for i in range(count)], minutes)
    kwargs = dict(
        now=NOW,
        temperature=48.0,
        tank=TANK,
        price_slots=prices,
        demand=[Bucket(NOW + timedelta(hours=h), 1.5) for h in range(24)],
        hold_until=NOW + timedelta(hours=5),
        window_start=NOW + timedelta(hours=5),
        window_end=NOW + timedelta(hours=6),
        window_target=55.0,
    )
    plain = simulate(**kwargs)
    traced = simulate(**kwargs, trace=True)
    assert plain.normal == traced.normal
    assert plain.optimized == traced.optimized
    assert plain.saving_percent == traced.saving_percent
    assert plain.optimized_trace == () and plain.normal_trace == ()
    assert len(traced.optimized_trace) == 96
    assert traced.optimized_trace[-1].temperature == pytest.approx(
        traced.optimized.final_temperature
    )
    assert min(step.temperature for step in traced.optimized_trace) == pytest.approx(
        min(traced.optimized.min_temperature, 48.0)
    )
    assert any(step.heating for step in traced.optimized_trace)


def _plan(next_charge=None, charge_end=None, status="price_hold"):
    return PricePlan(
        status=status,
        reason="x",
        next_charge=next_charge,
        charge_end=charge_end,
        expected_charge_minutes=None,
        planned_target=50.0,
        selected_price=None,
        current_price=1.0,
        savings_vs_current=None,
        price_slot_count=0,
        planning_deadline=None,
        confidence=80,
        window_active_now=False,
        next_peak_start=None,
        next_peak_end=None,
        next_peak_price=None,
        peak_avoidance_active=False,
    )


def _output(block=False):
    return SimpleNamespace(
        block=block,
        extra_hot_water=False,
        intent="hold" if block else "normal",
        reason="r",
    )


def _snapshot(confidence, shadow, block=False, slots=None):
    prices = SimpleNamespace(
        slots=tuple(_slots([1.0] * 12) if slots is None else slots),
        current_price=1.0,
        reason="valid",
    )
    return build_plan_snapshot(
        now=NOW,
        thresholds=_THRESHOLDS,
        min_confidence=50,
        temperature=52.0,
        confidence=confidence,
        prices=prices,
        plan=_plan(NOW + timedelta(hours=3), NOW + timedelta(hours=4)),
        shadow=shadow,
        output=_output(block),
        hold_until=NOW + timedelta(hours=3) if block else None,
        price_unit="SEK/kWh",
    )


def test_learning_snapshot_has_prices_but_no_forecast_or_window():
    shadow = simulate(
        now=NOW,
        temperature=52.0,
        tank=TANK,
        price_slots=_slots([1.0] * 12),
        demand=[],
        hold_until=None,
        window_start=None,
        window_end=None,
        window_target=None,
        trace=True,
    )
    data = _snapshot(0, shadow)
    assert data["forecast"] is None
    assert data["forecast_reason"] == "insufficient_confidence"
    assert data["plan"]["next_charge"] is None
    assert len(data["prices"]) == 12
    assert data["thresholds"] == {
        "absolute_minimum": 40.0,
        "comfort_minimum": 45.0,
        "normal_target": 50.0,
        "precharge_target": 55.0,
    }
    assert data["prices"][0]["start"].endswith("+00:00")


def test_ready_snapshot_exposes_trace_window_and_request():
    shadow = simulate(
        now=NOW,
        temperature=52.0,
        tank=TANK,
        price_slots=_slots([1.0] * 12),
        demand=[],
        hold_until=NOW + timedelta(hours=3),
        window_start=NOW + timedelta(hours=3),
        window_end=NOW + timedelta(hours=4),
        window_target=50.0,
        trace=True,
    )
    data = _snapshot(80, shadow, block=True)
    assert data["forecast_reason"] is None
    assert len(data["forecast"]["optimized"]) == 48
    assert data["plan"]["next_charge"] == (NOW + timedelta(hours=3)).isoformat()
    assert data["advisory"]["block"] is True
    assert data["advisory"]["hold_until"] == (NOW + timedelta(hours=3)).isoformat()
    assert _snapshot(80, None)["forecast_reason"] == "model_not_learned"
    assert _snapshot(80, shadow, slots=[])["forecast_reason"] == "prices_unavailable"


def _entry(**options):
    return SimpleNamespace(entry_id="e1", data={}, options=options)


def test_payload_states():
    disabled = plan_payload({}, _entry(), _THRESHOLDS, NOW)
    assert disabled["available"] is False and disabled["reason"] == "disabled"
    entry = _entry(
        hot_water_enabled=True,
        hot_water_temperature_entity="sensor.any_tank",
        hot_water_production_entity="sensor.any_power",
        electricity_price_entity="sensor.any_price",
    )
    assert plan_payload({}, entry, _THRESHOLDS, NOW)["reason"] == "not_running"
    coordinator = SimpleNamespace(chart_snapshot=None, data={})
    payload = plan_payload({"hot_water": coordinator}, entry, _THRESHOLDS, NOW)
    assert payload["reason"] == "no_data"
    assert payload["sources"] == {
        "temperature": "sensor.any_tank",
        "production": "sensor.any_power",
        "hygiene": None,
        "price": "sensor.any_price",
    }
    assert payload["production_threshold_w"] == PRODUCTION_ACTIVE_THRESHOLD_W == 50
    coordinator.chart_snapshot = _snapshot(80, None)
    fresh = plan_payload({"hot_water": coordinator}, entry, _THRESHOLDS, NOW)
    assert fresh["available"] is True and fresh["stale"] is False
    old = plan_payload(
        {"hot_water": coordinator}, entry, _THRESHOLDS, NOW + timedelta(minutes=6)
    )
    assert old["stale"] is True and old["forecast"] is None
    coordinator.data = {"status": "fallback", "reason": "invalid_temperature"}
    paused = plan_payload({"hot_water": coordinator}, entry, _THRESHOLDS, NOW)
    assert paused["available"] is False
    assert paused["fallback_reason"] == "invalid_temperature"
    assert "forecast" not in paused and "plan" not in paused
    assert len(paused["prices"]) == 12


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        ("50", "W", False),
        ("50.1", "W", True),
        ("0.05", "kW", False),
        ("0.051", "kW", True),
    ],
)
def test_production_threshold_is_unchanged(value, unit, expected):
    state = SimpleNamespace(
        entity_id="sensor.power",
        state=value,
        attributes={"unit_of_measurement": unit},
        last_reported=NOW,
    )
    assert _production(state, NOW) is expected


def _state(value, attributes, reported):
    return SimpleNamespace(
        state=value,
        attributes=attributes,
        last_reported=reported,
        last_updated=reported,
        last_changed=reported,
    )


def _run_coordinator(monkeypatch, *, break_snapshot):
    states = {
        "sensor.tank": _state("52", {"unit_of_measurement": "°C"}, NOW),
        "sensor.price": _state(
            "1",
            {"today": [1.0] * 12 + [4.0] * 4 + [0.5] * 8},
            NOW,
        ),
    }
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get), storage={})
    entry = SimpleNamespace(
        entry_id="chart",
        data={},
        options={
            "hot_water_temperature_entity": "sensor.tank",
            "electricity_price_entity": "sensor.price",
        },
    )
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator._startup_block_until = NOW.timestamp() - 1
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
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: NOW)
    if break_snapshot:

        def broken(**kwargs):
            raise RuntimeError("chart failure")

        monkeypatch.setattr(coordinator_module, "build_plan_snapshot", broken)
    asyncio.run(coordinator.async_initialize())
    results = [asyncio.run(coordinator._async_update_data()) for _ in range(3)]
    return coordinator, results


def test_chart_snapshot_never_changes_decisions(monkeypatch):
    with monkeypatch.context() as patch:
        normal, with_chart = _run_coordinator(patch, break_snapshot=False)
    with monkeypatch.context() as patch:
        broken, without_chart = _run_coordinator(patch, break_snapshot=True)
    assert normal.chart_snapshot is not None
    assert broken.chart_snapshot is None
    assert with_chart == without_chart
    assert normal.safety.as_dict() == broken.safety.as_dict()
    assert normal.charge.as_dict() == broken.charge.as_dict()
    assert with_chart[-1]["valid_until"] == without_chart[-1]["valid_until"]
    assert with_chart[-1]["reason"] != "coordinator_error"
