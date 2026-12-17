"""Offline regression: the controller and outlook share one weather fetch."""

import asyncio
from datetime import timedelta, UTC
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_safe_mode_output import setup_sensor  # noqa: F401, F811

from custom_components.pumpsteer import forecast
from custom_components.pumpsteer.sensor import ThermalOutlookSensor


@pytest.mark.parametrize("gap", [False, True])
def test_controller_and_outlook_share_weather_fetch(setup_sensor, monkeypatch, gap):  # noqa: F811
    sensor, states, clock = setup_sensor
    sensor._config_entry.options["weather_entity"] = "weather.test"
    states["weather.test"] = SimpleNamespace(state="cloudy", attributes={})
    states["sensor.price"] = SimpleNamespace(state="1.0", attributes={})
    monkeypatch.setattr(forecast.dt_util, "utcnow", lambda: clock[0], raising=False)
    monkeypatch.setattr(
        forecast.dt_util, "as_utc", lambda dt: dt.astimezone(UTC), raising=False
    )

    async def prices(cfg, now):
        return [1.0] * 24, ["normal"] * 24, 60, 0

    async def service(domain, action, data, **kwargs):
        if domain == "weather":
            return {
                "weather.test": {
                    "forecast": [
                        {
                            "datetime": clock[0].replace(minute=0, second=0)
                            + timedelta(hours=i),
                            "temperature": -3.0 - i / 4,
                        }
                        for i in range(24)
                        if not (gap and i == 1 and clock[0] == initial)
                    ]
                }
            }
        return None

    monkeypatch.setattr(sensor, "_get_prices", prices)
    sensor.hass.services.async_call = AsyncMock(side_effect=service)
    initial = clock[0]
    outlook = ThermalOutlookSensor(
        sensor.hass, sensor._config_entry, sensor._weather_cache
    )

    async def run():
        for i in range(11):
            await asyncio.gather(sensor.async_update(), outlook.async_update())
            if i < 2:
                assert sum(
                    c.args[0] == "weather"
                    for c in sensor.hass.services.async_call.await_args_list
                ) == (2 if gap and i == 1 else 1)
            clock[0] += timedelta(seconds=30)

    asyncio.run(run())
    calls = [
        c
        for c in sensor.hass.services.async_call.await_args_list
        if c.args[0] == "weather"
    ]
    assert sensor.state is not None
    assert len(calls) == 2
