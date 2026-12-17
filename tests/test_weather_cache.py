"""Simulated paired polls with live prices and absolute weather hours."""

import asyncio
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from custom_components.pumpsteer import forecast as f


@pytest.fixture
def feed(monkeypatch):
    x = NS(
        now=datetime(2026, 10, 25, 0, 45, tzinfo=UTC), value=5, cache=f.WeatherCache()
    )
    monkeypatch.setattr(f.dt_util, "utcnow", lambda: x.now, raising=False)
    monkeypatch.setattr(f.dt_util, "as_utc", lambda d: d.astimezone(UTC), raising=False)
    x.state = NS(state="cloudy", attributes={})
    x.price = {"start": x.now.replace(minute=0), "price": 1}

    def response(*args, **kw):
        base = x.now.replace(minute=0, second=0)
        return {
            kw["target"]["entity_id"]: {
                "forecast": [
                    {"datetime": base + timedelta(hours=i), "temperature": x.value}
                    for i in range(24)
                ]
            }
        }

    x.call = AsyncMock(side_effect=response)
    ha = NS(
        states=NS(
            get=lambda k: NS(attributes={"prices": [x.price]}) if k == "p" else x.state
        ),
        services=NS(async_call=x.call),
    )

    def read(diag=False, entity="weather.one", hours=24):
        return f.async_build_forecast(
            ha,
            weather_entity_id=entity,
            price_entity_id="p",
            cache=x.cache,
            diagnostic=diag,
            horizon_hours=hours,
        )

    x.read = read
    return x


def test_reuse_reprices_without_mutating_previous_forecast(feed):
    x = feed
    start = asyncio.run(x.read())
    fetched = x.cache.sample[1]
    x.price["price"] = 7
    x.value = -10
    x.now += timedelta(seconds=299)
    newer = asyncio.run(x.read())
    assert newer[0].outdoor_temp == 5 and newer[0].price == 7
    assert start[0].price == 1 and x.cache.sample[1] == fetched
    assert x.call.await_count == 1
    x.now += timedelta(seconds=1)
    assert asyncio.run(x.read())[0].outdoor_temp == -10
    assert start[0].outdoor_temp == 5 and x.call.await_count == 2


def test_dst_hour_rollover_and_short_provider(feed):
    x = feed
    x.now += timedelta(minutes=14)
    a = asyncio.run(x.read())
    x.now += timedelta(minutes=1)
    b = asyncio.run(x.read())
    assert len(a) == len(b) == 24 and b[-1].timestamp - a[-1].timestamp == timedelta(
        hours=1
    )
    assert x.call.await_count == 2
    asyncio.run(x.read(hours=4))
    asyncio.run(x.read(entity="weather.two"))
    x.cache.clear()
    asyncio.run(x.read(entity="weather.two"))
    assert x.call.await_count == 5


@pytest.mark.parametrize("reason", ["unavailable", "unknown", "restored", "missing"])
def test_source_loss_invalidates(feed, reason):
    x = feed
    asyncio.run(x.read())
    x.state = (
        None
        if reason == "missing"
        else NS(state=reason, attributes={"restored": reason == "restored"})
    )
    x.call.side_effect = TimeoutError
    assert asyncio.run(x.read())[0].outdoor_temp is None
    assert x.cache.sample is None


def test_failure_never_renews_previous_weather(feed):
    x = feed
    asyncio.run(x.read())
    x.now += timedelta(minutes=10)
    saved = x.call.side_effect
    for error in (TimeoutError, lambda *a, **k: {}, lambda *a, **k: None):
        x.call.side_effect = error
        assert asyncio.run(x.read())[0].outdoor_temp is None and x.cache.sample is None
    x.call.side_effect = saved
    x.value = None
    asyncio.run(x.read())
    assert x.cache.sample is None
    x.value = 12
    assert asyncio.run(x.read())[0].outdoor_temp == 12


def test_diagnostics_first_and_cancelled_writer(feed):
    x = feed

    async def check():
        a, b = await asyncio.gather(x.read(True), x.read())
        assert a == b and x.call.await_count == 1
        x.cache.clear()
        started = asyncio.Event()

        async def stalled(*a, **k):
            started.set()
            await asyncio.Event().wait()

        saved = x.call.side_effect
        x.call.side_effect = stalled
        task = asyncio.create_task(x.read())
        await started.wait()
        x.call.side_effect = saved
        assert (await asyncio.wait_for(x.read(True), 1))[0].outdoor_temp == 5
        assert not task.done() and x.cache.sample is None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert x.cache.pending is None
        await x.read()
        assert x.cache.sample

    asyncio.run(check())


def test_slow_diagnostic_cannot_block_or_overwrite_control(feed):
    x = feed

    async def check():
        release = asyncio.Event()
        started = asyncio.Event()
        saved = x.call.side_effect

        async def slow(*a, **k):
            result = saved(*a, **k)
            started.set()
            await release.wait()
            return result

        x.call.side_effect = slow
        task = asyncio.create_task(x.read(True))
        await started.wait()
        x.call.side_effect = saved
        x.value = 9
        await asyncio.wait_for(x.read(), 1)
        release.set()
        await task
        assert (await x.read())[0].outdoor_temp == 9 and x.call.await_count == 2

    asyncio.run(check())


def test_reload_in_flight_discards_old_result(feed):
    x = feed

    async def check():
        ready, release = asyncio.Event(), asyncio.Event()
        saved = x.call.side_effect

        async def old(*a, **k):
            result = saved(*a, **k)
            ready.set()
            await release.wait()
            return result

        x.call.side_effect = old
        previous = asyncio.create_task(x.read())
        await ready.wait()
        x.cache.clear()
        x.call.side_effect = saved
        x.value = 8
        await x.read(entity="weather.new")
        release.set()
        assert (await previous)[0].outdoor_temp is None
        assert (await x.read(entity="weather.new"))[0].outdoor_temp == 8
        assert x.call.await_count == 2

    asyncio.run(check())


@pytest.mark.parametrize("kind", ["repaired", "persistent", "short"])
def test_internal_gap_gets_one_control_retry_only(feed, kind):
    response = feed.call.side_effect

    def forecast(*args, **kwargs):
        result = response(*args, **kwargs)
        rows = result["weather.one"]["forecast"]
        if kind == "short":
            del rows[4:]
        elif kind == "persistent" or feed.call.await_count == 1:
            del rows[1]
        return result

    feed.call.side_effect = forecast
    first = asyncio.run(feed.read())
    assert len(first) == (4 if kind == "short" else 23)
    assert asyncio.run(feed.read(diag=True)) == first
    assert feed.call.await_count == 1
    for cycle in range(1, 15):
        feed.now += timedelta(seconds=30)
        feed.cache.begin_cycle()
        current = asyncio.run(feed.read())
        assert asyncio.run(feed.read(diag=True)) == current
        if kind == "repaired":
            assert len(current) == 24
            assert current[1].timestamp == first[1].timestamp - timedelta(hours=1)
        else:
            assert current == first
        if cycle == 1:
            assert feed.call.await_count == (1 if kind == "short" else 2)
    assert feed.call.await_count == (2 if kind == "short" else 3)


def test_unavailable_during_fetch_cannot_seed_recovery(feed):
    fetch = feed.call.side_effect

    def go_offline(*args, **kwargs):
        feed.state.state = "unavailable"
        return fetch(*args, **kwargs)

    feed.call.side_effect = go_offline
    asyncio.run(feed.read())
    assert feed.cache.sample is None
    feed.state.state = "cloudy"
    feed.call.side_effect = fetch
    feed.value = 8
    assert asyncio.run(feed.read())[0].outdoor_temp == 8
    assert feed.call.await_count == 2


def test_elapsed_time_expires_weather_even_if_wall_clock_stalls(feed, monkeypatch):
    monkeypatch.setattr(f, "monotonic", lambda: 10)
    asyncio.run(feed.read())
    monkeypatch.setattr(f, "monotonic", lambda: 310)
    feed.value = 9
    assert asyncio.run(feed.read())[0].outdoor_temp == 9
    assert feed.call.await_count == 2
