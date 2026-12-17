"""Optional domestic hot water advisory binary sensors."""

from __future__ import annotations

from . import _register_hot_water_platform


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Publish hot water requests only when the module is active."""
    _register_hot_water_platform(hass, entry, "binary_sensor", async_add_entities)
