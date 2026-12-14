"""Forward-only validation against later observations in a single brake episode."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components.pumpsteer.thermal_model import ThermalModel

START = datetime(2026, 10, 25, 0, 35, tzinfo=timezone.utc)


def observe(model, minute, indoor=21, points=(), outdoor=1):
    now = (START + timedelta(minutes=minute)).astimezone(ZoneInfo("Europe/Stockholm"))
    model.observe_shadow(now, indoor, outdoor, points, 0.9, 15, 20.5)


def fitted():
    model = ThermalModel()
    model.restore_k(0.01)
    return model


def test_frozen_profile_across_dst_and_changed_inputs():
    model = fitted()
    points = [
        SimpleNamespace(
            timestamp=START.replace(minute=0) + timedelta(hours=i), outdoor_temp=t
        )
        for i, t in [(2, -5), (1, 0)]
    ]
    expected = model.predict_drop_profile(21, 1, [0, -5], 180)
    observe(model, 0, points=points)
    points[0].outdoor_temp = 20
    model.restore_k(0.2)
    for minute in range(5, 181, 5):
        observe(model, minute, 21 - minute / 600, points, 10)
    data = model.shadow_diagnostics()
    assert data["180"]["predicted_c"] == pytest.approx(round(expected, 4))
    assert data["180"]["source"] == "weather_profile"
    assert data["60"]["actual_c"] == pytest.approx(0.1)
    assert data["120"]["actual_c"] == pytest.approx(0.2)
    assert data["180"]["actual_c"] == pytest.approx(0.3)
    for row in data.values():
        assert row["completed"] == 1
        assert row["status"] == "complete"
    assert not model.validated_sessions


@pytest.mark.parametrize(
    "indoor,actual,error", [(21, 0, -0.2), (21.1, -0.1, -0.3), (20.6, 0.4, 0.2)]
)
def test_signed_error_reference_and_skill(indoor, actual, error):
    model = fitted()
    observe(model, 0)
    for minute in range(5, 61, 5):
        observe(model, minute, indoor)
    row = model.shadow_diagnostics()["60"]
    assert row["actual_c"] == actual
    assert row["error_c"] == row["bias_c"] == error
    assert row["mae_c"] == abs(error)
    assert row["reference_mae_c"] == abs(actual)
    assert row["skill"] == (pytest.approx(1 - abs(error / actual)) if actual else None)


@pytest.mark.parametrize(
    "delay,status", [(0, "complete"), (2, "complete"), (2.01, "interrupted")]
)
def test_first_observation_at_or_after_target_with_two_minute_tolerance(delay, status):
    model = fitted()
    for minute in [*range(0, 60, 5), 59, 60 + delay]:
        observe(model, minute)
    data = model.shadow_diagnostics()
    assert data["60"]["status"] == status
    assert data["120"]["status"] == "pending"
    if status == "interrupted":
        assert data["60"]["reason"] == "missed_target"


@pytest.mark.parametrize("minute", [0, -1, 5.01])
def test_invalid_elapsed_time_blocks_reissue(minute):
    model = fitted()
    observe(model, 0)
    observe(model, minute)
    observe(model, 10)
    for row in model.shadow_diagnostics().values():
        assert row["reason"] == "observation_gap"
        assert row["interrupted"] == 1
        assert row["completed"] == 0


def test_partial_session_then_second_episode():
    model = fitted()
    for minute in range(0, 91, 5):
        observe(model, minute)
    model.interrupt_shadow("comfort_floor")
    observe(model, 91)
    data = model.shadow_diagnostics()
    assert data["60"]["completed"] == 1
    assert data["60"]["interrupted"] == 0
    assert data["120"]["reason"] == data["180"]["reason"] == "comfort_floor"
    model.end_shadow_episode()
    for minute in range(100, 161, 5):
        observe(model, minute, 21 if minute == 100 else 20.7)
    row = model.shadow_diagnostics()["60"]
    assert row["completed"] == 2
    assert row["mae_c"] == row["reference_mae_c"] == 0.15
    assert row["bias_c"] == -0.05


def test_unfitted_is_unavailable_once_without_using_fallback_k():
    model = ThermalModel()
    observe(model, 0)
    model.restore_k(0.01)
    observe(model, 1)
    model.interrupt_shadow("safe_mode")
    for row in model.shadow_diagnostics().values():
        assert row["status"] == "unavailable"
        assert row["unavailable"] == 1
        assert row["predicted_c"] is None
        assert row["interrupted"] == 0


def test_missing_hour_cannot_shift_later_weather_forward():
    model = fitted()
    observe(
        model,
        0,
        points=[
            SimpleNamespace(timestamp=START + timedelta(hours=2), outdoor_temp=-10)
        ],
    )
    row = model.shadow_diagnostics()["180"]
    assert row["source"] == "constant"
    assert row["predicted_c"] == 0.6
    assert len(json.dumps(model.shadow_state())) < 2500


def test_refit_keeps_completed_results_until_next_issue():
    model = fitted()
    for minute in range(0, 61, 5):
        observe(model, minute)
    model.end_shadow_episode()
    for minute in range(25):
        now = START + timedelta(minutes=minute + 70)
        indoor = 21 - minute * 0.005
        model.record_temp(now, indoor)
        model.collect_braking_sample(indoor, 1)
    assert model.fit()
    assert model.shadow_diagnostics()["60"]["completed"] == 1
    observe(model, 100)
    assert model.shadow_diagnostics()["60"]["completed"] == 0
    assert model.shadow_diagnostics()["60"]["status"] == "pending"
    assert model.shadow_state()["cohort"] == 1


def test_bad_forecast_never_leaves_partial_targets(monkeypatch):
    model = fitted()
    monkeypatch.setattr(model, "predict_drop_profile", lambda *args: float("nan"))
    observe(
        model,
        0,
        points=[SimpleNamespace(timestamp=START + timedelta(hours=1), outdoor_temp=3)],
    )
    observe(model, 1)
    for row in model.shadow_diagnostics().values():
        assert row["unavailable"] == 1
        assert row["reason"] == "diagnostic_error"
        assert row["predicted_c"] is None


def test_non_finite_measurements_cannot_corrupt_scores():
    model = fitted()
    observe(model, 0, outdoor=float("nan"))
    assert model.shadow_diagnostics()["60"]["status"] == "unavailable"
    model.end_shadow_episode()
    for minute in range(0, 60, 5):
        observe(model, minute)
    observe(model, 60, indoor=float("nan"))
    assert model.shadow_diagnostics()["60"]["reason"] == "missing_sensor"
    json.dumps(model.shadow_state(), allow_nan=False)
