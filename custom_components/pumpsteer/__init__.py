"""PumpSteer heat pump controller."""

import importlib
import logging
from asyncio import Lock
from contextlib import suppress
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .notify import async_setup_notifications
from .relay_guard import configured_relay_entity, create_relay_guard

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor", "number", "switch", "datetime", "binary_sensor"]


def _hot_water_options(entry: ConfigEntry) -> tuple[bool, str, str, str, str]:
    cfg = {**entry.data, **entry.options}
    return (
        cfg.get("hot_water_enabled") is True,
        cfg.get("hot_water_temperature_entity") or "",
        cfg.get("hot_water_production_entity") or "",
        cfg.get("hot_water_hygiene_entity") or "",
        # The control mode decides which entities exist and how charges are
        # supervised, so a change restarts the module.
        _hot_water_control_mode(cfg),
    )


def _hot_water_control_mode(cfg: dict[str, Any]) -> str:
    from .hot_water.const import control_mode

    return control_mode(cfg)


def _publish_hot_water_entities(runtime: dict[str, Any], entry: ConfigEntry) -> None:
    coordinator = runtime.get("hot_water")
    if coordinator is None:
        return
    from .hot_water.entities import binary_entities, sensor_entities

    factories = {"binary_sensor": binary_entities, "sensor": sensor_entities}
    live = runtime.setdefault("hot_water_entities", {})
    for platform, add_entities in runtime.get("hot_water_adders", {}).items():
        if platform in live:
            continue
        entities = factories[platform](coordinator, entry)
        live[platform] = entities
        add_entities(entities)


def _register_hot_water_platform(
    hass: HomeAssistant, entry: ConfigEntry, platform: str, add_entities: Any
) -> None:
    runtime = getattr(hass, "data", {}).get(DOMAIN, {}).get(entry.entry_id)
    if not isinstance(runtime, dict):
        return
    runtime.setdefault("hot_water_adders", {})[platform] = add_entities
    _publish_hot_water_entities(runtime, entry)


async def _async_stop_hot_water(runtime: dict[str, Any]) -> bool:
    coordinator = runtime.pop("hot_water", None)
    if coordinator is not None:
        coordinator.revoke("module_reloading", stop=True)
    removed = True
    live = runtime.get("hot_water_entities", {})
    for platform, entities in list(live.items()):
        for entity in entities:
            try:
                await entity.async_remove()
            except Exception:
                removed = False
                _LOGGER.exception("PumpSteer hot water entity could not be removed")
        if removed:
            live.pop(platform, None)
    if coordinator is not None:
        try:
            await coordinator.async_shutdown()
        except Exception:
            removed = False
            _LOGGER.exception("PumpSteer hot water module could not stop cleanly")
    return removed


def _remove_unused_heating_entity(
    hass: HomeAssistant, entry: ConfigEntry, mode: str
) -> None:
    """Drop the direct-control entity after leaving direct mode.

    Otherwise Home Assistant keeps it as an unavailable entity, which a
    heater automation must read as ON.
    """
    from .hot_water.const import CONTROL_DIRECT

    if mode == CONTROL_DIRECT:
        return
    try:
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{entry.entry_id}_dhw_heating_requested"
        )
        if entity_id:
            registry.async_remove(entity_id)
    except Exception:
        _LOGGER.debug("Unused WaterSteer heating entity not removed", exc_info=True)


async def _async_start_hot_water(
    hass: HomeAssistant, entry: ConfigEntry, runtime: dict[str, Any]
) -> None:
    from .hot_water.coordinator import HotWaterCoordinator

    coordinator = HotWaterCoordinator(hass, entry)
    runtime["hot_water"] = coordinator
    _remove_unused_heating_entity(hass, entry, coordinator.control_mode)
    try:
        await coordinator.async_initialize()
        if runtime.get("unloading"):
            return
        coordinator.start_hygiene_listener()
        await coordinator.async_refresh()
        if not runtime.get("unloading"):
            _publish_hot_water_entities(runtime, entry)
    except Exception:
        runtime.pop("hot_water", None)
        with suppress(Exception):
            await coordinator.async_shutdown()
        raise


async def _async_sync_panel(
    hass: HomeAssistant, exclude_entry_id: str | None = None
) -> None:
    """Add/remove the optional sidebar panel. Failures never block setup."""
    try:
        panel = await hass.async_add_import_executor_job(
            importlib.import_module, f"{__name__}.panel"
        )
        await panel.async_sync_panel(hass, exclude_entry_id)
    except Exception as err:
        _LOGGER.warning("PumpSteer panel could not be updated: %s", err)


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload only when the optional relay entity itself changes."""
    await _async_sync_panel(hass)

    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if not isinstance(runtime, dict):
        return

    old_relay = runtime.get("relay_entity", "")
    new_relay = configured_relay_entity(entry)
    if old_relay != new_relay:
        coordinator = runtime.get("hot_water")
        if coordinator is not None:
            coordinator.revoke("module_reloading")
        await hass.config_entries.async_reload(entry.entry_id)
        return

    async with runtime["hot_water_transition_lock"]:
        if runtime.get("unloading"):
            return
        options = _hot_water_options(entry)
        if runtime.get("hot_water_options") == options:
            return
        stopped = await _async_stop_hot_water(runtime)
        runtime["hot_water_options"] = options
        if options[0] and stopped:
            try:
                await _async_start_hot_water(hass, entry, runtime)
            except Exception:
                _LOGGER.exception("PumpSteer hot water module could not restart")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up PumpSteer from a config entry."""
    runtime: dict[str, Any] = {}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime

    runtime["notification_unsub"] = async_setup_notifications(hass, entry)
    runtime["relay_entity"] = configured_relay_entity(entry)
    runtime["relay_guard"] = create_relay_guard(hass, entry)
    runtime["hot_water_options"] = _hot_water_options(entry)
    runtime["hot_water_transition_lock"] = Lock()

    if runtime["hot_water_options"][0]:
        try:
            await _async_start_hot_water(hass, entry, runtime)
        except Exception:
            _LOGGER.exception("PumpSteer hot water module could not start")

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        runtime["options_unsub"] = entry.add_update_listener(_async_options_updated)
        relay_guard = runtime["relay_guard"]
        if relay_guard is not None:
            relay_guard.async_start()
    except Exception:
        coordinator = runtime.get("hot_water")
        if coordinator is not None:
            with suppress(Exception):
                await coordinator.async_shutdown()
        for key in ("options_unsub", "notification_unsub"):
            callback = runtime.get(key)
            if callable(callback):
                with suppress(Exception):
                    callback()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        raise

    await _async_sync_panel(hass)
    _LOGGER.info("PumpSteer integration setup completed")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload PumpSteer."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = runtime.get("hot_water") if isinstance(runtime, dict) else None
    if coordinator is not None:
        coordinator.revoke("module_unloading", stop=True)
    runtime["unloading"] = True
    async with runtime.setdefault("hot_water_transition_lock", Lock()):
        return await _async_finish_unload(hass, entry, runtime)


async def _async_finish_unload(
    hass: HomeAssistant, entry: ConfigEntry, runtime: dict
) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        runtime["unloading"] = False
        return False

    await _async_sync_panel(hass, exclude_entry_id=entry.entry_id)

    runtime = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
    if isinstance(runtime, dict):
        coordinator = runtime.get("hot_water")
        if coordinator is not None:
            with suppress(Exception):
                await coordinator.async_shutdown()
        relay_guard = runtime.get("relay_guard")
        if relay_guard is not None:
            await relay_guard.async_stop()

        for key in ("options_unsub", "notification_unsub"):
            callback = runtime.get(key)
            if callable(callback):
                with suppress(Exception):
                    callback()

    return True
