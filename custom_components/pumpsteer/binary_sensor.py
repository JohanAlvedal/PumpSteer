"""Optional domestic hot water advisory binary sensors."""

from __future__ import annotations

from .const import DOMAIN
from .hot_water.entities import binary_entities


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Publish hot water requests only when the module is active."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id, {}).get("hot_water")
    if coordinator is not None:
        async_add_entities(binary_entities(coordinator, entry))
