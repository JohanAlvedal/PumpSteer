"""Exercise the setup flow from form display through entry creation."""

import asyncio
from types import SimpleNamespace

import pytest

from custom_components.pumpsteer.config_flow import PumpSteerConfigFlow


def state(entity_id, value, **attributes):
    return SimpleNamespace(entity_id=entity_id, state=value, attributes=attributes)


def make_flow(*, today=None, tomorrow=None):
    sensors = {
        item.entity_id: item
        for item in (
            state(
                "sensor.indoor",
                "21",
                device_class="temperature",
                friendly_name="Living room",
            ),
            state(
                "sensor.outdoor",
                "3",
                device_class="temperature",
                friendly_name="Garden",
            ),
            state(
                "sensor.nordpool",
                "1.2",
                today=today,
                tomorrow=tomorrow,
                friendly_name="Nord Pool",
            ),
            state("sensor.other_prices", "unavailable"),
        )
    }
    flow = PumpSteerConfigFlow()
    flow.hass = SimpleNamespace(
        states=SimpleNamespace(
            get=sensors.get,
            async_all=lambda domain: [
                item for key, item in sensors.items() if key.startswith(f"{domain}.")
            ],
        )
    )
    flow.async_show_form = lambda **kwargs: kwargs
    return flow, sensors


@pytest.mark.parametrize(
    ("tomorrow", "separate", "valid_today"),
    [
        ([0.8] * 96, False, True),
        ([0.8] * 96, True, True),
        (None, False, True),
        (None, True, True),
        (None, False, False),
    ],
)
def test_setup_prices(tomorrow, separate, valid_today, monkeypatch):
    from datetime import datetime, timezone

    from custom_components.pumpsteer import config_flow

    monkeypatch.setattr(
        config_flow.dt_util,
        "now",
        lambda: datetime(2026, 12, 11, 12, tzinfo=timezone.utc),
    )
    flow, states = make_flow(
        today=[1.2] * (96 if valid_today else 95),
        tomorrow=None if separate else tomorrow,
    )
    if separate and tomorrow:
        states["sensor.other_prices"] = state(
            "sensor.other_prices", "0.8", tomorrow=tomorrow
        )
    form = asyncio.run(flow.async_step_user())
    assert form["step_id"] == "user"
    assert form["errors"] == {}
    assert form["description_placeholders"]["indoor"] == "Living room (21)"
    assert form["description_placeholders"]["outdoor"] == "Garden (3)"
    assert (
        "Nord Pool" in form["description_placeholders"]["price"]
        if valid_today
        else form["description_placeholders"]["price"] == "—"
    )

    user_input = {
        "indoor_temp_entity": "sensor.indoor",
        "real_outdoor_entity": "sensor.outdoor",
        "electricity_price_entity": "sensor.nordpool",
    }
    if separate:
        user_input["price_tomorrow_entity"] = "sensor.other_prices"
    result = asyncio.run(flow.async_step_user(user_input))
    if valid_today:
        assert result["data"] == user_input
    else:
        assert result["errors"] == {"electricity_price_entity": "invalid_today_prices"}
