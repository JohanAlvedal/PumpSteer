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


def _restore_sensor(monkeypatch, attrs):
    restored = _new_sensor()
    last_state = SimpleNamespace(state="5.0", attributes=attrs)
    monkeypatch.setattr(
        restored, "async_get_last_state", AsyncMock(return_value=last_state)
    )
    monkeypatch.setattr(
        restored,
        "async_get_last_extra_data",
        AsyncMock(return_value=None),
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
