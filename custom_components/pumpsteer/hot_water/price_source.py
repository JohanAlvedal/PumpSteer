"""Use PumpSteer's validated price slots independently of its PI update cycle."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ..sensor import PumpSteerSensor
from ..utils import detect_price_interval_minutes
from .price_planner import PriceSlot


@dataclass(frozen=True, slots=True)
class ValidatedPrices:
    slots: tuple[PriceSlot, ...]
    current_price: float | None
    reason: str


def _items(state: Any, primary: str, detailed: str) -> list[Any]:
    if state is None:
        return []
    attributes = state.attributes
    return PumpSteerSensor._prefer_timestamped_prices(
        attributes.get(primary), attributes.get(detailed)
    )


def read_validated_prices(
    hass: Any, config: dict[str, Any], now: datetime
) -> ValidatedPrices:
    """Return only complete, correctly aligned day lists for DHW planning."""
    today_entity = config.get("electricity_price_entity")
    if not today_entity:
        return ValidatedPrices((), None, "price_entity_missing")
    tomorrow_entity = config.get("price_tomorrow_entity") or today_entity
    today_state = hass.states.get(today_entity)
    tomorrow_state = hass.states.get(tomorrow_entity)
    if today_state is None or today_state.state in ("unknown", "unavailable"):
        return ValidatedPrices((), None, "price_entity_unavailable")
    if tomorrow_state is not None and tomorrow_state.state in (
        "unknown",
        "unavailable",
    ):
        tomorrow_state = None
    today = PumpSteerSensor._sort_by_utc_start(
        _items(today_state, "today", "raw_today")
    )
    has_tomorrow_list = tomorrow_state is not None and (
        isinstance(tomorrow_state.attributes.get("tomorrow"), list)
        or isinstance(tomorrow_state.attributes.get("raw_tomorrow"), list)
    )
    tomorrow = PumpSteerSensor._sort_by_utc_start(
        _items(tomorrow_state, "tomorrow", "raw_tomorrow")
        if has_tomorrow_list
        else _items(today_state, "tomorrow", "raw_tomorrow")
    )
    interval = detect_price_interval_minutes(today)
    today_prices = PumpSteerSensor._parse_price_day(today)
    if (
        today_prices
        and PumpSteerSensor._has_slot_timestamps(today)
        and PumpSteerSensor._has_slot_timestamps(tomorrow)
        and not PumpSteerSensor._price_day_matches_slots(today, now, interval)
    ):
        rollover_interval = detect_price_interval_minutes(tomorrow)
        rollover_prices = PumpSteerSensor._parse_price_day(tomorrow)
        if rollover_prices and PumpSteerSensor._price_day_matches_slots(
            tomorrow, now, rollover_interval
        ):
            today, tomorrow = tomorrow, []
            interval, today_prices = rollover_interval, rollover_prices
    if not today_prices or not PumpSteerSensor._price_day_matches_slots(
        today, now, interval
    ):
        return ValidatedPrices((), None, "today_prices_invalid")

    next_day = now + timedelta(days=1)
    tomorrow_prices = PumpSteerSensor._parse_price_day(tomorrow)
    if tomorrow_prices and not PumpSteerSensor._price_day_matches_slots(
        tomorrow, next_day, interval
    ):
        tomorrow_prices = None

    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_timestamp = midnight.timestamp()
    now_utc = now.astimezone(timezone.utc)
    all_prices = today_prices + (tomorrow_prices or [])
    slots = []
    current_price = None
    for index, price in enumerate(all_prices):
        slot_start = datetime.fromtimestamp(
            start_timestamp + index * interval * 60, tz=timezone.utc
        )
        slot_end = datetime.fromtimestamp(
            start_timestamp + (index + 1) * interval * 60, tz=timezone.utc
        )
        if slot_start <= now_utc < slot_end:
            current_price = price
        if slot_end > now_utc:
            slots.append(PriceSlot(slot_start, slot_end, price))
    return ValidatedPrices(
        tuple(slots),
        current_price,
        "valid" if tomorrow_prices is not None else "tomorrow_prices_unavailable",
    )
