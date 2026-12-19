"""Optional PumpSteer sidebar panel and admin-only sensor configuration.

Imported lazily from __init__.py so the control core never depends on the
frontend. Configuration changes go through existing config entry listeners.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, SHOW_PANEL_OPTION
from .settings import PUMPSTEER_VERSION
from .outdoor_temperature import OUTDOOR_MODE_KEY, outdoor_mode
from .panel_options import (
    HOT_WATER_FIELD_SET,
    OPTION_FIELD_SET,
    configured_hot_water_options,
    configured_options,
    normalize_hot_water_options,
    normalize_options,
    validate_hot_water_panel_options,
    validate_options,
)
from .sensor_config import (
    SENSOR_FIELDS,
    configured_sensor_fields,
    normalized_sensor_fields,
    validate_sensor_fields,
)

_LOGGER = logging.getLogger(__name__)

PANEL_URL_PATH = "pumpsteer"
STATIC_URL = "/pumpsteer_static"
WEBCOMPONENT = "pumpsteer-panel"
_DATA_KEY = "pumpsteer_frontend"

# Entity keys exposed to the panel: (domain, unique_id suffix or "" for entry_id).
_ENTITY_MAP: dict[str, tuple[str, str]] = {
    "control": ("sensor", ""),
    "controller_status": ("sensor", "_controller_status"),
    "savings": ("sensor", "_estimated_savings"),
    "outlook": ("sensor", "_thermal_outlook"),
    "indoor": ("sensor", "_indoor_temperature"),
    "outdoor": ("sensor", "_outdoor_temperature"),
    "target_temperature": ("number", "_target_temperature"),
    "aggressiveness": ("number", "_aggressiveness"),
    "house_inertia": ("number", "_house_inertia"),
    "summer_threshold": ("number", "_summer_threshold"),
    "preheat": ("switch", "_preheat_enabled"),
    "notifications": ("switch", "_notifications_enabled"),
    "ohmigo_push": ("switch", "_ohmigo_enabled"),
    "relay_guard": ("switch", "_ohmigo_relay_guard"),
    "holiday": ("switch", "_holiday_mode"),
    "holiday_start": ("datetime", "_holiday_start"),
    "holiday_end": ("datetime", "_holiday_end"),
    "dhw_block_requested": ("binary_sensor", "_dhw_block_requested"),
    "dhw_extra_requested": ("binary_sensor", "_dhw_extra_requested"),
    "dhw_heating_requested": ("binary_sensor", "_dhw_heating_requested"),
    "dhw_safety": ("binary_sensor", "_dhw_safety"),
    "dhw_temperature": ("sensor", "_dhw_temperature"),
    "dhw_status": ("sensor", "_dhw_status"),
    "dhw_remaining": ("sensor", "_dhw_remaining"),
    "dhw_confidence": ("sensor", "_dhw_confidence"),
}


@websocket_api.websocket_command({vol.Required("type"): "pumpsteer/entities"})
@callback
def _ws_entities(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Return the real entity IDs per config entry (no guessing in JS)."""
    registry = er.async_get(hass)
    result = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        entities = {
            key: registry.async_get_entity_id(
                domain, DOMAIN, f"{entry.entry_id}{suffix}"
            )
            for key, (domain, suffix) in _ENTITY_MAP.items()
        }
        result.append(
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "version": PUMPSTEER_VERSION,
                "hot_water_enabled": (
                    {**entry.data, **entry.options}.get("hot_water_enabled") is True
                ),
                "entities": entities,
            }
        )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {vol.Required("type"): "pumpsteer/hot_water/plan", vol.Required("entry_id"): str}
)
@callback
def _ws_hot_water_plan(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Return read-only hot water chart data; never changes a decision."""
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    from homeassistant.util import dt as dt_util

    from .hot_water.chart import plan_payload
    from .hot_water.coordinator import _THRESHOLDS

    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    connection.send_result(
        msg["id"], plan_payload(runtime, entry, _THRESHOLDS, dt_util.utcnow())
    )


def _source_entry(hass: HomeAssistant, connection, msg: dict[str, Any]):
    """Resolve only a PumpSteer entry; fail closed for unknown entries."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "PumpSteer entry not found")
        return None
    return entry


@websocket_api.websocket_command(
    {vol.Required("type"): "pumpsteer/sensor_config/get", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def _ws_sensor_config_get(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Return the editable sensor selections for an administrator."""
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    connection.send_result(
        msg["id"],
        {"entry_id": entry.entry_id, "values": configured_sensor_fields(entry)},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "pumpsteer/sensor_config/save",
        vol.Required("entry_id"): str,
        vol.Required("expected"): dict,
        vol.Required("values"): dict,
    }
)
@websocket_api.require_admin
@callback
def _ws_sensor_config_save(
    hass: HomeAssistant, connection, msg: dict[str, Any]
) -> None:
    """Write only sensor fields, retaining all unrelated options."""
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return

    incoming = msg["values"]
    expected = msg["expected"]
    if set(incoming) != set(SENSOR_FIELDS) or set(expected) != set(SENSOR_FIELDS):
        connection.send_error(msg["id"], "invalid_fields", "Unexpected sensor fields")
        return
    if not all(
        isinstance(value, str) for value in (*incoming.values(), *expected.values())
    ):
        connection.send_error(msg["id"], "invalid_format", "Sensor IDs must be strings")
        return

    current = configured_sensor_fields(entry)
    if expected != current:
        connection.send_result(
            msg["id"], {"success": False, "conflict": True, "values": current}
        )
        return

    values = normalized_sensor_fields(incoming)
    # The legacy five-field editor cannot change the backup.
    backup = entry.options.get(
        "outdoor_temp_entity_2", entry.data.get("outdoor_temp_entity_2")
    )
    # The outdoor source mode decides which outdoor fields are required.
    mode = outdoor_mode({**entry.data, **entry.options})
    errors = validate_sensor_fields(hass, {**values, OUTDOOR_MODE_KEY: mode})
    if backup and not values["real_outdoor_entity"]:
        errors["real_outdoor_entity"] = "required"
    if backup and values["real_outdoor_entity"] == backup:
        errors["real_outdoor_entity"] = "duplicate_outdoor_sensor"
    if errors:
        connection.send_result(msg["id"], {"success": False, "errors": errors})
        return

    if values != current:
        # Updating the config entry triggers the existing update listeners.
        # Preserve unrelated Ohmigo, pricing, notification and future options.
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **values}
        )
    connection.send_result(msg["id"], {"success": True, "values": values})


@websocket_api.websocket_command(
    {vol.Required("type"): "pumpsteer/config/get", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def _ws_config_get(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Read all editable native integration options for the admin panel.

    The answer includes the WaterSteer fields so the panel loads everything in
    one call; saving them goes through ``pumpsteer/hot_water/config/save``.
    """
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    values = {**configured_options(entry), **configured_hot_water_options(entry)}
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "values": values})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "pumpsteer/config/save",
        vol.Required("entry_id"): str,
        vol.Required("expected"): dict,
        vol.Required("values"): dict,
    }
)
@websocket_api.require_admin
@callback
def _ws_config_save(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Save only allowlisted options after checking concurrent edits."""
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    incoming = msg["values"]
    expected = msg["expected"]
    if set(incoming) != OPTION_FIELD_SET or set(expected) != OPTION_FIELD_SET:
        connection.send_error(msg["id"], "invalid_fields", "Unexpected option fields")
        return
    current = configured_options(entry)
    if expected != current:
        connection.send_result(
            msg["id"], {"success": False, "conflict": True, "values": current}
        )
        return
    normalized, errors = normalize_options(incoming)
    if not errors:
        errors = validate_options(hass, normalized)
    if errors:
        connection.send_result(msg["id"], {"success": False, "errors": errors})
        return
    if normalized != current:
        # Preserve unrelated options, including future backup sensor settings.
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **normalized}
        )
    connection.send_result(msg["id"], {"success": True, "values": normalized})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "pumpsteer/hot_water/config/get",
        vol.Required("entry_id"): str,
    }
)
@websocket_api.require_admin
@callback
def _ws_hot_water_config_get(
    hass: HomeAssistant, connection, msg: dict[str, Any]
) -> None:
    """Read only the WaterSteer options for an administrator."""
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    connection.send_result(
        msg["id"],
        {"entry_id": entry.entry_id, "values": configured_hot_water_options(entry)},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "pumpsteer/hot_water/config/save",
        vol.Required("entry_id"): str,
        vol.Required("expected"): dict,
        vol.Required("values"): dict,
    }
)
@websocket_api.require_admin
@callback
def _ws_hot_water_config_save(
    hass: HomeAssistant, connection, msg: dict[str, Any]
) -> None:
    """Save only the WaterSteer options after checking concurrent edits.

    The handler is a synchronous callback: reading the current options,
    comparing them with ``expected`` and writing the merged options happen in
    one event-loop step, so no other save can interleave.
    """
    entry = _source_entry(hass, connection, msg)
    if entry is None:
        return
    incoming = msg["values"]
    expected = msg["expected"]
    if set(incoming) != HOT_WATER_FIELD_SET or set(expected) != HOT_WATER_FIELD_SET:
        connection.send_error(msg["id"], "invalid_fields", "Unexpected option fields")
        return
    current = configured_hot_water_options(entry)
    if expected != current:
        connection.send_result(
            msg["id"], {"success": False, "conflict": True, "values": current}
        )
        return
    normalized, errors = normalize_hot_water_options(incoming)
    if not errors:
        errors = validate_hot_water_panel_options(hass, normalized)
    if errors:
        connection.send_result(msg["id"], {"success": False, "errors": errors})
        return
    if normalized != current:
        # Every PumpSteer and unrelated option is kept as it is.
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **normalized}
        )
    connection.send_result(msg["id"], {"success": True, "values": normalized})


def _file_mtime(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


def _panel_wanted(hass: HomeAssistant, exclude_entry_id: str | None) -> bool:
    return any(
        bool(entry.options.get(SHOW_PANEL_OPTION, False))
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.entry_id != exclude_entry_id
    )


async def async_sync_panel(
    hass: HomeAssistant, exclude_entry_id: str | None = None
) -> None:
    """Register or remove the sidebar panel to match the options."""
    state = hass.data.setdefault(
        _DATA_KEY, {"static": False, "ws": False, "panel": False}
    )
    wanted = _panel_wanted(hass, exclude_entry_id)

    if wanted and not state["panel"]:
        if not state["static"]:
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        STATIC_URL, str(Path(__file__).parent / "frontend"), False
                    )
                ]
            )
            state["static"] = True
        if not state["ws"]:
            websocket_api.async_register_command(hass, _ws_entities)
            websocket_api.async_register_command(hass, _ws_sensor_config_get)
            websocket_api.async_register_command(hass, _ws_sensor_config_save)
            websocket_api.async_register_command(hass, _ws_config_get)
            websocket_api.async_register_command(hass, _ws_config_save)
            websocket_api.async_register_command(hass, _ws_hot_water_plan)
            websocket_api.async_register_command(hass, _ws_hot_water_config_get)
            websocket_api.async_register_command(hass, _ws_hot_water_config_save)
            state["ws"] = True
        js_file = Path(__file__).parent / "frontend" / "pumpsteer-panel.js"
        mtime = await hass.async_add_executor_job(_file_mtime, js_file)
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL_PATH,
            webcomponent_name=WEBCOMPONENT,
            sidebar_title="PumpSteer",
            sidebar_icon="mdi:heat-pump-outline",
            # Version + file mtime busts the browser cache whenever the file changes.
            module_url=f"{STATIC_URL}/pumpsteer-panel.js?v={PUMPSTEER_VERSION}-{mtime}",
            require_admin=False,
        )
        state["panel"] = True
        _LOGGER.info("PumpSteer panel registered at /%s", PANEL_URL_PATH)
    elif not wanted and state["panel"]:
        frontend.async_remove_panel(hass, PANEL_URL_PATH)
        state["panel"] = False
        _LOGGER.info("PumpSteer panel removed")
