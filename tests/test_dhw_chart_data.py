"""Chart data for the hot water panel must be observational only."""

import asyncio
import json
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


def _run_coordinator(monkeypatch, *, break_snapshot, break_diagnostics=False):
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
    if break_diagnostics:

        def broken_diagnostics(**kwargs):
            raise RuntimeError("diagnostics failure")

        monkeypatch.setattr(coordinator_module, "build_diagnostics", broken_diagnostics)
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


# ── Diagnostics block (observational only) ──────────────────────────────────


def test_diagnostics_never_change_decisions(monkeypatch):
    with monkeypatch.context() as patch:
        normal, with_diagnostics = _run_coordinator(patch, break_snapshot=False)
    with monkeypatch.context() as patch:
        broken, without_diagnostics = _run_coordinator(
            patch, break_snapshot=False, break_diagnostics=True
        )
    assert normal.diagnostics is not None
    assert broken.diagnostics is None
    # Only the observational stage name may differ; it is None when the
    # diagnostics fail.
    assert all(item["decision_stage"] is None for item in without_diagnostics)
    assert all(item["decision_stage"] for item in with_diagnostics)

    def strip(results):
        return [
            {k: v for k, v in item.items() if k != "decision_stage"} for item in results
        ]

    assert strip(with_diagnostics) == strip(without_diagnostics)
    assert normal.safety.as_dict() == broken.safety.as_dict()
    assert normal.charge.as_dict() == broken.charge.as_dict()
    assert with_diagnostics[-1]["reason"] != "coordinator_error"


def test_diagnostics_follow_the_code_order_and_bind_to_the_decision(monkeypatch):
    coordinator, results = _run_coordinator(monkeypatch, break_snapshot=False)
    diagnostics = coordinator.diagnostics
    published = results[-1]
    assert diagnostics["decision_timestamp"] == published["decision_timestamp"]
    assert diagnostics["calculated"] is True
    assert [step["stage"] for step in diagnostics["trace"]] == [
        "input_validation",
        "thermal_learning",
        "usage_learning",
        "autonomy_margin",
        "price_planning",
        "temperature_classification",
        "confidence_guard",
        "horizon",
        "shadow",
        "input_guard",
        "safety_supervisor",
        "charge_controller",
        "arbitration",
        "finalize",
    ]
    final = diagnostics["trace"][-1]
    assert final["intent"] == published["control_intent"] == "hold"
    assert diagnostics["decision_stage"] == "horizon"
    assert diagnostics["output"]["requested"]["block"] is published["block"]
    assert diagnostics["output"]["physical_control"] == "not_confirmed"
    assert diagnostics["output"]["command"] is None
    assert diagnostics["inputs"]["temperature"]["reason"] == "ok"
    assert diagnostics["inputs"]["production"]["reason"] == "not_configured"
    assert diagnostics["inputs"]["hygiene"]["reason"] == "not_configured"
    assert diagnostics["price"]["planner"]["reason"] == published["price_plan_reason"]
    assert diagnostics["price"]["source"]["reason"] == published["price_reason"]
    assert diagnostics["equipment"]["control_mode"] == "advisory"
    # JSON-safe without a custom encoder, with UTC timestamps.
    text = json.dumps(diagnostics)
    assert "+00:00" in diagnostics["generated_at"]
    assert json.loads(text) == diagnostics


def test_startup_guard_is_named_as_the_stage_that_changed_the_decision(monkeypatch):
    with monkeypatch.context() as patch:
        coordinator, _ = _run_coordinator(patch, break_snapshot=False)
    coordinator._startup_block_until = NOW.timestamp() + 600
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: NOW)
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10),
    )
    result = asyncio.run(coordinator._async_update_data())
    assert result["reason"] == "startup_verification"
    diagnostics = coordinator.diagnostics
    assert diagnostics["decision_stage"] == diagnostics["intent_stage"] == "input_guard"
    guard = next(s for s in diagnostics["trace"] if s["stage"] == "input_guard")
    assert guard["changed_intent"] is True and guard["intent"] == "normal"
    assert diagnostics["safety"]["startup_verification_active"] is True


def test_shadow_veto_stays_visible_when_a_later_guard_rewrites_the_reason(
    monkeypatch,
):
    with monkeypatch.context() as patch:
        coordinator, _ = _run_coordinator(patch, break_snapshot=False)
    coordinator.entry.options["hot_water_production_entity"] = "sensor.power"
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: NOW)
    monkeypatch.setattr(
        coordinator_module,
        "optimize_horizon",
        lambda **kwargs: HorizonDecision(
            "hold", "safe_to_hold_for_price_plan", 80, 0, 0, None, False
        ),
    )
    monkeypatch.setattr(
        coordinator.thermal_model,
        "estimate",
        lambda *_: ThermalEstimate(0.3, 5.0, None, None, 80, 80, 100, 100.0, 10, 10),
    )
    breach = SimpleNamespace(
        optimized=SimpleNamespace(min_temperature=40.0),
        normal=SimpleNamespace(min_temperature=47.0),
        saving_percent=None,
        optimized_trace=(),
        normal_trace=(),
    )
    monkeypatch.setattr(coordinator, "_shadow", lambda *args: breach)
    result = asyncio.run(coordinator._async_update_data())
    assert result["reason"] == "production_signal_unavailable"
    trace = {step["stage"]: step for step in coordinator.diagnostics["trace"]}
    assert trace["shadow"]["veto"] is True
    assert trace["shadow"]["reason"] == "shadow_simulation_predicts_comfort_breach"
    assert trace["shadow"]["changed_intent"] is True
    assert trace["input_guard"]["reason"] == "production_signal_unavailable"
    assert trace["input_guard"]["changed_reason"] is True
    assert coordinator.diagnostics["intent_stage"] == "shadow"
    assert coordinator.diagnostics["decision_stage"] == "input_guard"
    assert coordinator.diagnostics["inputs"]["production"]["reason"] == "unavailable"


@pytest.mark.parametrize("path", ["revoke", "expiry", "error", "withdrawn"])
def test_withdrawn_decisions_never_keep_old_diagnostics(monkeypatch, path):
    coordinator, _ = _run_coordinator(monkeypatch, break_snapshot=False)
    assert coordinator.diagnostics["calculated"] is True
    if path == "revoke":
        coordinator.revoke("test_revoke")
        expected = "test_revoke"
    elif path == "expiry":

        async def expire():
            coordinator.async_set_updated_data(
                coordinator._finalize(coordinator_module._fallback("x"))
            )
            coordinator._expire_request(coordinator._expiry_generation)

        asyncio.run(expire())
        expected = "decision_expired"
    elif path == "error":

        async def broken():
            raise RuntimeError("boom")

        monkeypatch.setattr(coordinator, "_calculate", broken)
        coordinator.data = asyncio.run(coordinator._async_update_data())
        expected = "coordinator_error"
    else:

        async def withdrawn():
            coordinator.revoke("revoked_during_calculation")
            return {"block": True, "status": "holding", "reason": "late"}

        monkeypatch.setattr(coordinator, "_calculate", withdrawn)
        coordinator.data = asyncio.run(coordinator._async_update_data())
        expected = "revoked_during_calculation"
    diagnostics = coordinator.diagnostics
    assert coordinator.data["reason"] == expected
    assert diagnostics["decision_timestamp"] == coordinator.data["decision_timestamp"]
    assert diagnostics["calculated"] is False
    assert [step["stage"] for step in diagnostics["trace"]] == ["finalize"]
    assert diagnostics["trace"][0]["reason"] == expected
    assert diagnostics["inputs"] is None and diagnostics["thermal"] is None
    assert diagnostics["price"] is None and diagnostics["safety"] is None
    assert diagnostics["output"]["requested"]["block"] is False


def test_payload_only_returns_diagnostics_for_the_published_decision():
    entry = _entry(hot_water_enabled=True)
    diagnostics = {
        "generation": 7,
        "generated_at": NOW.isoformat(),
        "decision_timestamp": NOW.isoformat(),
    }
    published = {"status": "holding", "decision_timestamp": NOW.isoformat()}
    coordinator = SimpleNamespace(
        chart_snapshot=_snapshot(80, None),
        data=published,
        diagnostics=diagnostics,
        diagnostics_published=published,
        _diagnostics_generation=7,
    )
    runtime = {"hot_water": coordinator}
    current = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert current["diagnostics"] is diagnostics
    assert current["diagnostics_reason"] is None
    # The five-minute display limit, not the 90-second request validity.
    still_shown = plan_payload(runtime, entry, _THRESHOLDS, NOW + timedelta(minutes=4))
    assert still_shown["diagnostics"] is diagnostics
    stale = plan_payload(runtime, entry, _THRESHOLDS, NOW + timedelta(minutes=6))
    assert stale["diagnostics"] is None and stale["diagnostics_reason"] == "stale"
    # A different result with the same timestamp is still a different decision.
    coordinator.data = dict(published)
    same_time = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert same_time["diagnostics"] is None
    assert same_time["diagnostics_reason"] == "mismatch"
    coordinator.data = published
    coordinator._diagnostics_generation = 8
    newer = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert newer["diagnostics_reason"] == "mismatch"
    coordinator._diagnostics_generation = 7
    coordinator.data = {"status": "holding", "decision_timestamp": "other"}
    coordinator.diagnostics_published = coordinator.data
    mismatch = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert mismatch["diagnostics"] is None
    assert mismatch["diagnostics_reason"] == "mismatch"
    coordinator.data = {
        "status": "fallback",
        "reason": "invalid_temperature",
        "decision_timestamp": NOW.isoformat(),
    }
    coordinator.diagnostics_published = coordinator.data
    fallback = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert fallback["available"] is False
    assert fallback["diagnostics"] is diagnostics
    coordinator.diagnostics = None
    missing = plan_payload(runtime, entry, _THRESHOLDS, NOW)
    assert missing["diagnostics"] is None
    assert missing["diagnostics_reason"] == "no_data"
    disabled = plan_payload(runtime, _entry(hot_water_enabled=False), _THRESHOLDS, NOW)
    assert "diagnostics" not in disabled


def _estimate(**overrides):
    values = dict(
        standby_loss_c_per_hour=0.55,
        heating_rate_c_per_hour=6.0,
        projected_temperature_1h=None,
        minutes_to_comfort=None,
        loss_confidence=40,
        heating_confidence=60,
        observation_count=300,
        observation_hours=40.0,
        passive_segment_count=5,
        heating_segment_count=3,
        passive_hours=9.6,
        ambient_estimate_c=19.0,
        loss_model="newton",
        validation_error_c=0.5,
        loss_coefficient_per_hour=0.012,
        passive_loss_c_per_hour=0.42,
    )
    values.update(overrides)
    return ThermalEstimate(**values)


def test_thermal_diagnostics_separate_learned_and_effective_loss():
    from custom_components.pumpsteer.hot_water.chart import _thermal_section

    section = _thermal_section(_estimate())
    assert section["learned"]["passive_loss_c_per_hour"] == 0.42
    assert section["effective_loss_c_per_hour"] == 0.55
    assert section["loss_model"] == "newton"
    assert section["limited_by"] == ["passive_hours"]
    assert section["confidence_factors"]["hours_factor"] == 0.4
    runs = _thermal_section(_estimate(passive_hours=30.0, passive_segment_count=2))
    assert runs["limited_by"] == ["passive_runs"]
    validation = _thermal_section(_estimate(passive_hours=30.0, validation_error_c=1.5))
    assert validation["limited_by"] == ["validation_error"]
    assert validation["confidence_factors"]["validation_factor"] < 1.0
    empty = _thermal_section(_estimate(passive_segment_count=0, passive_hours=0.0))
    assert empty["limited_by"] == ["no_passive_runs"]
    ready = _thermal_section(
        _estimate(passive_hours=30.0, loss_confidence=100, validation_error_c=None)
    )
    assert ready["limited_by"] == []


def test_overlapping_updates_keep_their_own_calculation(monkeypatch):
    coordinator, _ = _run_coordinator(monkeypatch, break_snapshot=False)
    seen = []
    original = coordinator._record_diagnostics

    def record(calculation, published, now):
        seen.append((calculation, published))
        original(calculation, published, now)

    async def slow_save():
        # Yield inside the calculation so the two updates interleave.
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    monkeypatch.setattr(coordinator, "_record_diagnostics", record)
    monkeypatch.setattr(coordinator, "_save_safety", slow_save)
    coordinator._safety_dirty = True

    async def both():
        return await asyncio.gather(
            coordinator._async_update_data(), coordinator._async_update_data()
        )

    results = asyncio.run(both())
    calculated = [item for item in seen if item[0]]
    # The first update to finish publishes; the overlapping one sees the
    # changed expiry generation and discards its own calculation.
    assert len(calculated) == 1
    calculation, published = calculated[0]
    assert calculation["output"].intent == published["control_intent"]
    assert results[0]["decision_timestamp"] == published["decision_timestamp"]
    assert (
        coordinator.diagnostics["decision_timestamp"]
        == (published["decision_timestamp"])
    )
    assert coordinator._pending_calculation is None


# ── Final check of items 1–3 ────────────────────────────────────────────────


@pytest.mark.parametrize("cause", ["module_stopped", "absolute_hold_duration_reached"])
def test_finalize_fallback_never_presents_the_replaced_calculation(monkeypatch, cause):
    coordinator, results = _run_coordinator(monkeypatch, break_snapshot=False)
    assert results[-1]["block"] is True
    original = coordinator._calculate

    async def calculate_then_replace():
        result = await original()
        if cause == "module_stopped":
            coordinator._active = False
        else:
            coordinator.safety.hold_since = (
                NOW.timestamp() - coordinator_module.ABSOLUTE_MAX_HOLD_HOURS * 3600
            )
        return result

    monkeypatch.setattr(coordinator, "_calculate", calculate_then_replace)
    coordinator._active = True
    published = asyncio.run(coordinator._async_update_data())
    diagnostics = coordinator.diagnostics
    assert published["status"] == "fallback" and published["reason"] == cause
    assert diagnostics["calculated"] is False
    assert diagnostics["plan_valid"] is False
    assert diagnostics["discarded_by_finalize"] == cause
    assert [step["stage"] for step in diagnostics["trace"]] == ["finalize"]
    assert diagnostics["price"] is None and diagnostics["thermal"] is None
    assert diagnostics["safety"] is None and diagnostics["charge"] is None
    assert diagnostics["output"]["requested"]["kind"] == "none"


def test_state_copies_are_taken_before_storage_awaits(monkeypatch):
    coordinator, _ = _run_coordinator(monkeypatch, break_snapshot=False)
    history_before = list(coordinator.charge.self_start_history)
    lockout_before = coordinator.safety.hold_lockout_until

    async def concurrent_change_during_save():
        # Stands in for a revoke or overlapping update during the await.
        await asyncio.sleep(0)
        coordinator.safety.hold_lockout_until = NOW.timestamp() + 3600
        coordinator.charge.self_start_history.append(True)

    monkeypatch.setattr(coordinator, "_save_safety", concurrent_change_during_save)
    coordinator._safety_dirty = True
    asyncio.run(coordinator._async_update_data())
    diagnostics = coordinator.diagnostics
    assert diagnostics["calculated"] is True
    assert diagnostics["safety"]["hold_lockout_until"] == (
        None
        if lockout_before is None
        else datetime.fromtimestamp(lockout_before, UTC).isoformat()
    )
    assert diagnostics["charge"]["self_start_history"] == history_before
    assert coordinator.charge.self_start_history == [*history_before, True]


def test_diagnostics_expose_debug_fields_without_deciding(monkeypatch):
    coordinator, results = _run_coordinator(monkeypatch, break_snapshot=False)
    diagnostics = coordinator.diagnostics
    assert diagnostics["plan_valid"] is True
    assert diagnostics["discarded_by_finalize"] is None
    assert diagnostics["limits"] == {
        "absolute_minimum": _THRESHOLDS.absolute_minimum,
        "comfort_minimum": _THRESHOLDS.comfort_minimum,
        "normal_target": _THRESHOLDS.normal_target,
        "precharge_target": _THRESHOLDS.precharge_target,
        "minimum_confidence": coordinator_module._MIN_CONFIDENCE,
        "temperature_change_max_age_seconds": 7200,
        "production_report_max_age_seconds": 7200,
        "hygiene_report_max_age_seconds": 7200,
    }
    assert diagnostics["validity"] == {
        "diagnostics_max_age_seconds": 300,
        "request_validity_seconds": 90,
        "request_valid_until": results[-1]["valid_until"],
    }
    assert diagnostics["demand_risk"] == 0
    assert diagnostics["trace"][7]["stage"] == "horizon"
    assert diagnostics["trace"][7]["demand_risk"] == 0
    assert diagnostics["output"]["requested"]["kind"] == "block"
    assert diagnostics["inputs"]["temperature"]["report_age_seconds"] == 0
    # Not configured in this setup, so there is no report to age.
    assert diagnostics["inputs"]["production"]["report_age_seconds"] is None
    assert diagnostics["inputs"]["hygiene"]["report_age_seconds"] is None


def test_debug_fields_report_signal_ages(monkeypatch):
    from custom_components.pumpsteer.hot_water.chart import build_diagnostics

    diagnostics = build_diagnostics(
        calculation={
            "temperature_reason": "ok",
            "production_reason": "ok",
            "production_reported": NOW - timedelta(minutes=3),
            "hygiene_reason": "ok",
            "hygiene_reported": NOW - timedelta(minutes=40),
        },
        published={"extra_hot_water": True},
        generation=1,
        now=NOW,
        control_mode="advisory",
    )
    assert diagnostics["inputs"]["production"]["report_age_seconds"] == 180
    assert diagnostics["inputs"]["hygiene"]["report_age_seconds"] == 2400
    assert diagnostics["output"]["requested"]["kind"] == "extra_hot_water"
    assert diagnostics["plan_valid"] is False


def _peak_plan(start, end, peak_start, peak_end):
    from dataclasses import replace

    return replace(
        _plan(start, end),
        next_peak_start=peak_start,
        next_peak_end=peak_end,
    )


def test_selected_window_excludes_peak_is_checked_against_the_window():
    from custom_components.pumpsteer.hot_water.chart import _window_excludes_peak

    hour = timedelta(hours=1)
    peak = (NOW + 4 * hour, NOW + 6 * hour)
    assert _window_excludes_peak(_peak_plan(NOW, NOW + 2 * hour, *peak)) is True
    assert _window_excludes_peak(_peak_plan(NOW + 6 * hour, NOW + 7 * hour, *peak))
    assert _window_excludes_peak(_peak_plan(NOW + 3 * hour, NOW + 5 * hour, *peak)) is (
        False
    )
    assert _window_excludes_peak(_peak_plan(NOW, NOW + 2 * hour, None, None)) is None
    assert _window_excludes_peak(_peak_plan(None, None, *peak)) is None


@pytest.mark.parametrize("temperature", [46.0, 48.0, 51.0, 54.0])
@pytest.mark.parametrize("autonomy_hours", [4, 8, 20])
def test_real_planner_windows_never_overlap_the_detected_peak(
    temperature, autonomy_hours
):
    from custom_components.pumpsteer.hot_water.chart import _price_section
    from custom_components.pumpsteer.hot_water.price_planner import plan_price_window

    prices = [1.0, 0.8, 0.6, 3.0, 3.5, 3.2, 0.4, 0.3, 0.5, 1.0, 1.2, 0.9] * 2
    plan = plan_price_window(
        now=NOW,
        current_temperature=temperature,
        comfort_minimum=45.0,
        normal_target=50.0,
        precharge_target=55.0,
        predicted_autonomy_minutes=autonomy_hours * 60,
        autonomy_confidence=90,
        heating_rate_c_per_hour=6.0,
        current_price=1.0,
        price_slots=_slots(prices),
    )
    assert plan.next_peak_start is not None
    excludes = _price_section(None, plan, None)["planner"]["peak"][
        "selected_window_excludes_peak"
    ]
    if plan.next_charge is None:
        assert excludes is None
    else:
        overlaps = (
            plan.next_charge < plan.next_peak_end
            and plan.charge_end > plan.next_peak_start
        )
        assert excludes is (not overlaps) is True


@pytest.mark.parametrize(
    ("intent", "guarded", "status", "kind"),
    [
        ("hold", None, "holding", "price_wait"),
        ("precharge", None, "precharging", "economic_preheat"),
        ("boost", None, "precharging", "economic_preheat"),
        (
            "heat",
            ("heat", "selected_price_window_active"),
            "heating",
            "economic_charge",
        ),
        ("heat", ("heat", "comfort_recovery_requires_heat"), "heating", None),
        ("force_heat", None, "heating", None),
        ("normal", None, "learning", None),
        ("hold", None, "fallback", None),
    ],
)
def test_optimization_kind_reads_the_published_decision(intent, guarded, status, kind):
    from custom_components.pumpsteer.hot_water.chart import build_diagnostics

    calculation = {}
    if guarded:
        calculation["guarded"] = HorizonDecision(
            guarded[0], guarded[1], 80, 0, 0, None, False
        )
    diagnostics = build_diagnostics(
        calculation=calculation,
        published={"control_intent": intent, "status": status},
        generation=1,
        now=NOW,
        control_mode="advisory",
    )
    assert diagnostics["optimization"] == {"active": kind is not None, "kind": kind}


def test_temperature_ages_cover_change_and_report(monkeypatch):
    coordinator, _ = _run_coordinator(monkeypatch, break_snapshot=False)
    temperature = coordinator.diagnostics["inputs"]["temperature"]
    assert temperature["changed_age_seconds"] == 0
    assert temperature["report_age_seconds"] == 0
    assert coordinator.diagnostics["optimization"] == {
        "active": True,
        "kind": "price_wait",
    }
