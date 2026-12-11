import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers.selector import selector

from .const import (
    NOTIFICATION_COOLDOWN_CHOICES,
    NOTIFICATION_COOLDOWN_OPTION,
    NOTIFICATION_LEVEL_OPTION,
    NOTIFICATION_LEVELS,
    OHMIGO_RELAY_ENTITY,
    SAVINGS_KWH_OPTION,
    SHOW_PANEL_OPTION,
)
from .savings import DEFAULT_KWH_PER_C_HOUR, MAX_KWH_PER_C_HOUR, MIN_KWH_PER_C_HOUR

_LOGGER = logging.getLogger(__name__)

DOMAIN = "pumpsteer"


class PumpSteerOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for PumpSteer."""

    async def async_step_init(self, user_input=None):
        """Manage the options flow."""
        errors = {}

        entry = self.config_entry
        current_data = {**entry.data, **entry.options}

        weather_only = current_data.get(
            "display_weather_entity"
        ) and not current_data.get("real_outdoor_entity")
        outdoor_marker = vol.Optional if weather_only else vol.Required

        # Build list of number entities for the Ohmigo dropdown.
        number_entities = sorted(
            s.entity_id for s in self.hass.states.async_all("number")
        )

        if user_input is not None:
            try:
                entity_errors = self._validate_entities(user_input)
                errors = {**entity_errors}

                if not errors:
                    data = {
                        **user_input,
                        "price_tomorrow_entity": user_input.get("price_tomorrow_entity")
                        or "",
                    }
                    return self.async_create_entry(title="", data=data)

            except Exception as err:
                _LOGGER.exception("Options flow save failed: %s", err)
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "indoor_temp_entity",
                        default=current_data.get("indoor_temp_entity"),
                    ): selector(
                        {"entity": {"domain": "sensor", "device_class": "temperature"}}
                    ),
                    outdoor_marker(
                        "real_outdoor_entity",
                        description={
                            "suggested_value": current_data.get("real_outdoor_entity")
                            or None
                        },
                    ): selector(
                        {"entity": {"domain": "sensor", "device_class": "temperature"}}
                    ),
                    vol.Optional(
                        "weather_entity",
                        description={
                            "suggested_value": current_data.get("weather_entity")
                        },
                    ): selector({"entity": {"domain": "weather"}}),
                    vol.Required(
                        "electricity_price_entity",
                        default=current_data.get(
                            "electricity_price_entity",
                            "sensor.elpris_today",
                        ),
                    ): selector({"entity": {"domain": "sensor"}}),
                    vol.Optional(
                        "price_tomorrow_entity",
                        description={
                            "suggested_value": current_data.get("price_tomorrow_entity")
                            or None
                        },
                    ): selector({"entity": {"domain": "sensor"}}),
                    vol.Optional(
                        "notify_service",
                        default=current_data.get("notify_service", ""),
                    ): selector({"text": {}}),
                    vol.Optional(
                        NOTIFICATION_LEVEL_OPTION,
                        default=current_data.get(NOTIFICATION_LEVEL_OPTION, "all"),
                    ): selector(
                        {
                            "select": {
                                "options": [
                                    {
                                        "value": "all",
                                        "label": "All price notifications",
                                    },
                                    {"value": "braking_only", "label": "Braking only"},
                                    {"value": "off", "label": "No price notifications"},
                                ],
                                "mode": "dropdown",
                            }
                        }
                    ),
                    vol.Optional(
                        NOTIFICATION_COOLDOWN_OPTION,
                        default=str(
                            current_data.get(NOTIFICATION_COOLDOWN_OPTION, "0")
                        ),
                    ): selector(
                        {
                            "select": {
                                "options": [
                                    {"value": "0", "label": "No repeat limit"},
                                    {"value": "30", "label": "30 minutes"},
                                    {
                                        "value": "60",
                                        "label": "60 minutes (recommended)",
                                    },
                                    {"value": "120", "label": "120 minutes"},
                                ],
                                "mode": "dropdown",
                            }
                        }
                    ),
                    vol.Optional(
                        "ohmigo_entity",
                        default=current_data.get("ohmigo_entity", ""),
                    ): selector(
                        {
                            "select": {
                                "options": number_entities,
                                "custom_value": True,
                                "mode": "dropdown",
                            }
                        }
                    ),
                    vol.Optional(
                        OHMIGO_RELAY_ENTITY,
                        description={
                            "suggested_value": current_data.get(OHMIGO_RELAY_ENTITY, "")
                        },
                    ): selector({"entity": {"domain": "switch"}}),
                    vol.Optional(
                        "ohmigo_interval_minutes",
                        default=current_data.get("ohmigo_interval_minutes", 5),
                    ): selector(
                        {
                            "number": {
                                "min": 1,
                                "max": 60,
                                "step": 1,
                                "unit_of_measurement": "min",
                                "mode": "slider",
                            }
                        }
                    ),
                    vol.Optional(
                        "modbus_service",
                        default=current_data.get("modbus_service", ""),
                    ): selector({"text": {}}),
                    vol.Optional(
                        "modbus_payload_template",
                        default=current_data.get("modbus_payload_template", ""),
                    ): selector({"text": {"multiline": True}}),
                    vol.Optional(
                        "modbus_interval_minutes",
                        default=current_data.get("modbus_interval_minutes", 5),
                    ): selector(
                        {
                            "number": {
                                "min": 1,
                                "max": 60,
                                "step": 1,
                                "unit_of_measurement": "min",
                                "mode": "slider",
                            }
                        }
                    ),
                    vol.Optional(
                        SAVINGS_KWH_OPTION,
                        default=current_data.get(
                            SAVINGS_KWH_OPTION, DEFAULT_KWH_PER_C_HOUR
                        ),
                    ): selector(
                        {
                            "number": {
                                "min": MIN_KWH_PER_C_HOUR,
                                "max": MAX_KWH_PER_C_HOUR,
                                "step": 0.01,
                                "mode": "box",
                            }
                        }
                    ),
                    vol.Optional(
                        SHOW_PANEL_OPTION,
                        default=current_data.get(SHOW_PANEL_OPTION, False),
                    ): selector({"boolean": {}}),
                }
            ),
            errors=errors,
        )

    def _validate_entities(self, user_input):
        """Validate that entities exist and are available."""
        errors = {}

        required_entities = {
            "indoor_temp_entity": "Indoor temperature sensor",
            "real_outdoor_entity": "Outdoor temperature sensor",
            "electricity_price_entity": "Electricity price sensor",
        }

        cfg = {**self.config_entry.data, **self.config_entry.options}
        if (
            cfg.get("display_weather_entity")
            and not cfg.get("real_outdoor_entity")
            and not user_input.get("real_outdoor_entity")
        ):
            del required_entities["real_outdoor_entity"]

        for field, description in required_entities.items():
            entity_id = user_input.get(field)
            if not entity_id:
                errors[field] = "required"
                continue
            if not self._entity_exists(entity_id):
                _LOGGER.warning("%s not found: %s", description, entity_id)
                errors[field] = "entity_not_found"
                continue
            if not self._entity_available(entity_id):
                _LOGGER.warning("%s unavailable: %s", description, entity_id)
                errors[field] = "entity_unavailable"

        outdoor = user_input.get("real_outdoor_entity")
        if outdoor and "real_outdoor_entity" not in errors:
            state = self.hass.states.get(outdoor)
            if not outdoor.startswith("sensor.") or state.attributes.get(
                "display_only"
            ):
                errors["real_outdoor_entity"] = "physical_outdoor_required"

        # Restrict notification preferences to recognized selection values.
        level = user_input.get(NOTIFICATION_LEVEL_OPTION, "all")
        if level not in NOTIFICATION_LEVELS:
            errors[NOTIFICATION_LEVEL_OPTION] = "invalid_notification_setting"

        cooldown = user_input.get(NOTIFICATION_COOLDOWN_OPTION, "0")
        if str(cooldown) not in {str(value) for value in NOTIFICATION_COOLDOWN_CHOICES}:
            errors[NOTIFICATION_COOLDOWN_OPTION] = "invalid_notification_setting"

        # weather_entity is optional — validate only if set
        weather = user_input.get("weather_entity")
        if weather and not self._entity_exists(weather):
            errors["weather_entity"] = "entity_not_found"

        # ohmigo_entity is optional — validate only if set
        ohmigo = user_input.get("ohmigo_entity", "")
        if ohmigo and not self._entity_exists(ohmigo):
            errors["ohmigo_entity"] = "entity_not_found"

        # Relay Guard is optional. A configured relay must exist, but it may be
        # temporarily unavailable when options are saved.
        relay = user_input.get(OHMIGO_RELAY_ENTITY, "")
        if relay and not self._entity_exists(relay):
            errors[OHMIGO_RELAY_ENTITY] = "entity_not_found"

        return errors

    def _entity_exists(self, entity_id: str) -> bool:
        """Return True if the entity exists."""
        return self.hass.states.get(entity_id) is not None

    def _entity_available(self, entity_id: str) -> bool:
        """Return True if the entity is available."""
        entity = self.hass.states.get(entity_id)
        if not entity:
            return False
        return entity.state not in {
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
            "unavailable",
            "unknown",
        }
