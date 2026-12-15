"""Regression tests for thermal model restoration on Home Assistant startup."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.pumpsteer.sensor import PumpSteerSensor


def _new_sensor():
    hass = SimpleNamespace(
        is_running=False,
        bus=SimpleNamespace(async_listen_once=lambda *args: lambda: None),
    )
    entry = SimpleNamespace(
        entry_id="thermal-restore",
        data={},
        options={},
        add_update_listener=lambda callback: lambda: None,
    )
    return PumpSteerSensor(hass, entry)


def _restore_sensor(monkeypatch, attrs, extra=None):
    restored = _new_sensor()
    last_state = SimpleNamespace(state="5.0", attributes=attrs)
    monkeypatch.setattr(
        restored, "async_get_last_state", AsyncMock(return_value=last_state)
    )
    monkeypatch.setattr(
        restored,
        "async_get_last_extra_data",
        AsyncMock(return_value=extra),
        raising=False,
    )
    asyncio.run(restored.async_added_to_hass())
    return restored


def test_restart_keeps_unfitted_thermal_k_invalid(monkeypatch):
    original = _new_sensor()
    attrs = original._base_attrs(
        indoor=21, target=21, outdoor=5, price_category="normal", aggressiveness=3
    )
    assert attrs["thermal_k"] == 0.05
    assert attrs["thermal_k_valid"] is False
    attrs["thermal_learning_sessions"] = 2

    restored = _restore_sensor(monkeypatch, attrs)
    assert restored._thermal_model.is_valid is False
    assert restored._thermal_model.learning_sessions == 2


@pytest.mark.parametrize("k", [0.0123, 0.05])
def test_restart_restores_valid_learned_k(monkeypatch, k):
    attrs = {"thermal_k": k, "thermal_k_valid": True, "thermal_k_samples": 40}
    model = _restore_sensor(monkeypatch, attrs)._thermal_model
    assert model.is_valid is True
    assert model.k == k
    assert model.sample_count == 40


def test_restart_restores_legacy_k_without_validity_flag(monkeypatch):
    model = _restore_sensor(monkeypatch, {"thermal_k": 0.021})._thermal_model
    assert model.is_valid is True
    assert model.k == 0.021


def test_shadow_restart_preserves_completed_and_interrupts_pending(monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone
    from homeassistant.helpers import restore_state

    monkeypatch.setattr(restore_state, "ExtraStoredData", object, raising=False)
    sensor = _new_sensor()
    model = sensor._thermal_model
    model.restore_k(0.01)
    model.restore_diagnostics(
        sample_count=40,
        fit_rmse=0.1,
        learning_sessions=10,
        validated_sessions=4,
        prediction_mae=0.1,
        validation_mean_drop=0.4,
    )
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for minute in range(0, 61, 5):
        model.observe_shadow(start + timedelta(minutes=minute), 21, 5, (), 1, 15, 20)
    attrs = sensor._base_attrs(21, 21, 5, "expensive", 3)
    sensor._was_braking_last_cycle = True
    saved = json.loads(json.dumps(sensor.extra_restore_state_data.as_dict()))
    assert "weather" not in json.dumps(saved)
    extra = SimpleNamespace(as_dict=lambda: saved)
    restored = _restore_sensor(monkeypatch, attrs, extra)._thermal_model
    assert (
        restored.k,
        restored.confidence,
        restored.validated_sessions,
        restored.learning_sessions,
    ) == (model.k, model.confidence, 4, 10)
    restored.observe_shadow(start + timedelta(minutes=61), 20, 5, (), 1, 15, 20)
    data = restored.shadow_diagnostics()
    assert data["60"] == model.shadow_diagnostics()["60"]
    assert data["120"]["reason"] == data["180"]["reason"] == "restart"
    assert data["120"]["interrupted"] == 1
    assert data["120"]["completed"] == 0


def test_corrupt_shadow_state_cannot_block_legacy_restore(monkeypatch):
    state = _new_sensor()._thermal_model.shadow_state()
    state["scores"]["180"]["absolute"] = float("nan")
    extra = SimpleNamespace(as_dict=lambda: {"thermal_shadow": state})
    model = _restore_sensor(monkeypatch, {"thermal_k": 0.012}, extra)._thermal_model
    assert model.k == 0.012
    assert model.shadow_diagnostics()["180"]["status"] == "idle"


def test_mixed_validation_history_survives_sensor_restore(monkeypatch):
    legacy = {
        "thermal_k": 0.015,
        "thermal_validated_sessions": 27,
        "thermal_prediction_mae_c": 0.13,
    }
    sensor = _restore_sensor(monkeypatch, legacy)
    from datetime import datetime, timedelta, timezone

    for day, drop in enumerate([0.5, 0.1], start=1):
        model = sensor._thermal_model
        start = datetime(2026, 1, day, tzinfo=timezone.utc)
        model.start_validation_session(start, 21, 5)
        for minute in range(1, 61):
            now = start + timedelta(minutes=minute)
            assert model.update_validation_session(now, 21 - drop * minute / 60, 5)
        model.end_validation_session(now, 21 - drop)
        attrs = sensor._base_attrs(21, 21, 5, "expensive", 3)
        sensor = _restore_sensor(monkeypatch, attrs)
    restored = sensor._thermal_model
    assert restored.validation_mean_drop == pytest.approx(0.3)
    assert restored.validation_drop_count == 2
    assert restored.validated_sessions == 29
    assert restored.relative_prediction_error == pytest.approx(1.185, abs=0.01)
