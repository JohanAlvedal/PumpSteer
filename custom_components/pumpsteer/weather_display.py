"""Read-only current outdoor temperature from a weather entity."""

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorEntity
from homeassistant.util import dt as dt_util

from .utils import safe_float

_MAX_REPORT_AGE = timedelta(hours=1)


def current_weather_temperature(state, now: datetime) -> float | None:
    """Return Celsius from current conditions with a recent HA report."""
    if (
        state is None
        or not state.entity_id.startswith("weather.")
        or state.state in ("unknown", "unavailable")
        or state.attributes.get("restored")
    ):
        return None

    reported = getattr(state, "last_reported", None)
    if not isinstance(reported, datetime) or reported.utcoffset() is None:
        return None
    age = now - reported
    if not timedelta(0) <= age <= _MAX_REPORT_AGE:
        return None

    raw = state.attributes.get("temperature")
    value = safe_float(raw) if not isinstance(raw, bool) else None
    if value is None:
        return None
    unit = state.attributes.get("temperature_unit")
    if unit == "°F":
        value = (value - 32) / 1.8
    elif unit != "°C":
        return None
    return safe_float(value, min_val=-273.15)


class PumpSteerWeatherDisplaySensor(SensorEntity):
    """Expose current weather on its own entity, outside the control path."""

    _attr_has_entity_name = True
    _attr_translation_key = "weather_display_temperature"
    _attr_device_class = "temperature"
    _attr_native_unit_of_measurement = "°C"
    _attr_native_value = None
    _attr_available = False

    def __init__(self, source, controller):
        self._source = source
        self._attr_unique_id = f"{controller.unique_id}_weather_display_temperature"
        self._attr_device_info = controller._attr_device_info
        self._attr_extra_state_attributes = {
            "source_entity": source,
            "display_only": True,
        }

    async def async_update(self):
        self._attr_native_value = current_weather_temperature(
            self.hass.states.get(self._source), dt_util.now()
        )
        self._attr_available = self._attr_native_value is not None
