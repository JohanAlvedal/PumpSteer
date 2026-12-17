import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.selector import selector

from .options_flow import PumpSteerOptionsFlowHandler
from .outdoor_temperature import (
    OUTDOOR_MODE_KEY,
    OUTDOOR_MODE_SENSOR,
    OUTDOOR_MODE_WEATHER,
    OUTDOOR_MODES,
)

_LOGGER = logging.getLogger(__name__)
DOMAIN = "pumpsteer"


class PumpSteerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PumpSteer."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial setup step."""
        errors = {}

        if user_input is not None:
            combined = {**user_input}
            errors = self._validate_entities(user_input)

            if not errors:
                return self.async_create_entry(title="PumpSteer", data=combined)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("indoor_temp_entity"): selector(
                        {"entity": {"domain": "sensor", "device_class": "temperature"}}
                    ),
                    # Optional in the schema: weather-only mode may run without
                    # an own outdoor sensor. _validate_entities enforces the rest.
                    vol.Optional("real_outdoor_entity"): selector(
                        {"entity": {"domain": "sensor", "device_class": "temperature"}}
                    ),
                    vol.Optional("weather_entity"): selector(
                        {"entity": {"domain": "weather"}}
                    ),
                    vol.Optional(
                        OUTDOOR_MODE_KEY, default=OUTDOOR_MODE_SENSOR
                    ): selector(
                        {
                            "select": {
                                "options": list(OUTDOOR_MODES),
                                "translation_key": OUTDOOR_MODE_KEY,
                                "mode": "dropdown",
                            }
                        }
                    ),
                    vol.Required(
                        "electricity_price_entity",
                        default="sensor.elpris_today",
                    ): selector({"entity": {"domain": "sensor"}}),
                    vol.Required(
                        "price_tomorrow_entity",
                        default="sensor.elpris_tomorrow",
                    ): selector({"entity": {"domain": "sensor"}}),
                }
            ),
            errors=errors,
        )

    def _validate_entities(self, user_input: dict) -> dict:
        """Validate selected entities."""
        errors = {}
        mode = user_input.get(OUTDOOR_MODE_KEY) or OUTDOOR_MODE_SENSOR
        if mode not in OUTDOOR_MODES:
            errors[OUTDOOR_MODE_KEY] = "invalid_outdoor_mode"
            mode = OUTDOOR_MODE_SENSOR

        required_fields = (
            "indoor_temp_entity",
            "real_outdoor_entity",
            "electricity_price_entity",
            "price_tomorrow_entity",
        )

        if mode != OUTDOOR_MODE_SENSOR:
            required_fields = (*required_fields, "weather_entity")
        for field in required_fields:
            entity_id = user_input.get(field)
            if not entity_id:
                # Weather-only mode: an own outdoor sensor is an optional fallback.
                if field == "real_outdoor_entity" and mode == OUTDOOR_MODE_WEATHER:
                    continue
                errors[field] = (
                    "required_for_outdoor_mode"
                    if field == "weather_entity"
                    else "required"
                )
                continue
            if not self._entity_exists(entity_id):
                errors[field] = "entity_not_found"
                continue
            if not self._entity_available(entity_id):
                errors[field] = "entity_unavailable"

        return errors

    def _entity_exists(self, entity_id: str) -> bool:
        """Return True if the entity exists in Home Assistant."""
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

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow handler."""
        return PumpSteerOptionsFlowHandler()
