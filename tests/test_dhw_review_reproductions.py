"""Reproduce open findings from the independent PR #314 review.

Expected failures document behavior pending an approved production change.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components import pumpsteer
from custom_components.pumpsteer.hot_water.config import validate_hot_water_options
from custom_components.pumpsteer.hot_water.coordinator import (
    HotWaterCoordinator,
    _production,
    _temperature,
)
from custom_components.pumpsteer.hot_water.entities import binary_entities
from custom_components.pumpsteer.hot_water.price_planner import (
    PriceSlot,
    _cheapest_contiguous_window,
)
from custom_components.pumpsteer.hot_water.price_source import read_validated_prices
from custom_components.pumpsteer.hot_water.thermal_model import DhwThermalModel
from custom_components.pumpsteer.sensor import PumpSteerSensor


def _state(value, attributes=None, reported=None):
    return SimpleNamespace(
        state=value,
        attributes=attributes or {},
        last_reported=reported,
    )


def _runtime(states, options=None):
    hass = SimpleNamespace(
        states=SimpleNamespace(get=states.get),
        storage={},
    )
    entry = SimpleNamespace(entry_id="review", data={}, options=options or {})
    return hass, entry


@pytest.mark.xfail(strict=True, reason="First repeated hour uses the second hour price")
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


@pytest.mark.xfail(strict=True, reason="Fold-aware elapsed time is not used")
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


@pytest.mark.xfail(strict=True, reason="Spring gap is counted as elapsed time")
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


@pytest.mark.xfail(strict=True, reason="Coordinator samples a retained state again")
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


@pytest.mark.xfail(strict=True, reason="A nearly day-old tank reading remains eligible")
def test_tank_reading_without_recent_liveness_proof_cannot_authorize_blocking():
    now = datetime.now(timezone.utc)
    state = _state(
        "52",
        {"unit_of_measurement": "°C"},
        now - timedelta(hours=23),
    )
    assert _temperature(state, now) is None


@pytest.mark.xfail(strict=True, reason="Production signal has no freshness guard")
def test_old_production_state_is_not_treated_as_current():
    old = datetime.now(timezone.utc) - timedelta(days=2)
    assert _production(_state("on", reported=old)) is None


@pytest.mark.xfail(strict=True, reason="Unknown power units are interpreted as watts")
def test_non_power_sensor_is_not_accepted_as_production_signal():
    assert _production(_state("100", {"unit_of_measurement": "°C"})) is None


@pytest.mark.xfail(strict=True, reason="Options validation accepts non-power sensors")
def test_production_source_selector_rejects_non_power_units():
    hass, _ = _runtime({"sensor.wrong": _state("100", {"unit_of_measurement": "°C"})})
    errors = validate_hot_water_options(
        hass,
        {"hot_water_enabled": True, "hot_water_production_entity": "sensor.wrong"},
    )
    assert errors == {"hot_water_production_entity": "unsupported_unit"}


@pytest.mark.xfail(strict=True, reason="Coordinator shutdown retains the last request")
def test_shutdown_clears_a_previous_block_request():
    hass, entry = _runtime({})
    coordinator = HotWaterCoordinator(hass, entry)
    coordinator.data = {"block": True}
    block = binary_entities(coordinator, entry)[0]
    assert block.is_on is True

    asyncio.run(coordinator.async_shutdown())
    assert block.is_on is False


@pytest.mark.xfail(strict=True, reason="DHW source changes reload the house entry")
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
                    "hot_water_options": (True, "sensor.old", ""),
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


@pytest.mark.xfail(
    strict=True, reason="Restored model timestamps are not bounded by now"
)
def test_future_thermal_history_is_rejected_on_restore():
    model = DhwThermalModel()
    future = datetime.now(timezone.utc).timestamp() + 365 * 86400
    model.restore({"observations": [{"timestamp": future, "temperature": 52.0}]})
    assert model.observation_count == 0
