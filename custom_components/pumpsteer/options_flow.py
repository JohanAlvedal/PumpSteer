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
from .outdoor_temperature import (
    OUTDOOR_BACKUP_KEY,
    OUTDOOR_MODE_KEY,
    OUTDOOR_MODE_SENSOR,
    OUTDOOR_MODES,
    OUTDOOR_SENSOR_WEIGHT_KEY,
    OUTDOOR_WEATHER_WEIGHT_KEY,
)
from .indoor_temperature import INDOOR_KEYS, INDOOR_WEIGHT_KEYS
from .savings import DEFAULT_KWH_PER_C_HOUR, MAX_KWH_PER_C_HOUR, MIN_KWH_PER_C_HOUR
from .sensor_config import validate_sensor_fields
from .hot_water.config import validate_hot_water_options
from .hot_water.const import (
    CONTROL_BLOCK_ONLY,
    CONTROL_MODE,
    CONTROL_MODES,
    ENABLED,
    HYGIENE_ENTITY,
    PRODUCTION_CHANGE_DRIVEN,
    PRODUCTION_ENTITY,
    TEMPERATURE_ENTITY,
)
from .utils import safe_float


def _same_value(left, right) -> bool:
    """Compare form values, treating a cleared field like a missing one."""
    if left in (None, "") and right in (None, ""):
        return True
    return left == right


def _displayed_values(schema, keys=None) -> dict:
    """Return the value each form field shows: its default or suggestion."""
    shown = {}
    for marker in schema.schema:
        key = str(marker)
        if keys is not None and key not in keys:
            continue
        if marker.default is not vol.UNDEFINED:
            shown[key] = marker.default()
        else:
            description = getattr(marker, "description", None) or {}
            shown[key] = description.get("suggested_value")
    return shown


_LOGGER = logging.getLogger(__name__)

DOMAIN = "pumpsteer"


class PumpSteerOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for PumpSteer."""

    async def async_step_init(self, user_input=None):
        """Manage the options flow."""
        errors = {}

        entry = self.config_entry
        current_data = {**entry.data, **entry.options}

        # Build list of number entities for the Ohmigo dropdown.
        number_entities = sorted(
            s.entity_id for s in self.hass.states.async_all("number")
        )

        if user_input is not None:
            try:
                values, conflicts = self._merge_submitted(
                    user_input, current_data, number_entities
                )
                if conflicts:
                    # Someone saved the same field elsewhere (for example in
                    # the panel) while this dialog was open. Show the current
                    # values instead of silently overwriting either change.
                    errors["base"] = "concurrent_change"
                    user_input = None
                else:
                    entity_errors = self._validate_entities(values)
                    errors = {**entity_errors}

                if not errors:
                    # Options this form does not show (for example WaterSteer
                    # fields of a disabled module) are kept as they are.
                    form_keys = self._form_keys
                    kept = {
                        key: value
                        for key, value in entry.options.items()
                        if key not in form_keys
                    }
                    return self.async_create_entry(title="", data={**kept, **values})

            except Exception as err:
                _LOGGER.exception("Options flow save failed: %s", err)
                errors["base"] = "unknown"

        schema = self._schema(current_data, user_input, number_entities)
        self._form_keys = frozenset(str(marker) for marker in schema.schema)
        self._shown = _displayed_values(schema)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

    def _merge_submitted(self, user_input, current_data, number_entities):
        """Combine a submitted form with options saved elsewhere meanwhile.

        A field the user did not touch keeps its current saved value. A field
        the user changed is taken from the form, unless it was also changed
        elsewhere since the form was shown, which is reported as a conflict.
        The comparison and the save run in one event-loop step without awaits.
        """
        shown = getattr(self, "_shown", None)
        form_keys = getattr(self, "_form_keys", None)
        if shown is None or form_keys is None:
            # No form was shown in this flow (direct submit): legacy behavior.
            self._form_keys = frozenset(user_input)
            return {**user_input}, []
        # Build the comparison form with WaterSteer's fields always present:
        # whether they are shown depends on the enabled flag, which the user
        # or the panel may have changed since the form was shown.
        now = _displayed_values(
            self._schema(current_data, {ENABLED: True}, number_entities), form_keys
        )
        values: dict = {}
        conflicts: list[str] = []
        for key in form_keys:
            before = shown.get(key)
            if _same_value(now.get(key), before):
                # Nothing changed elsewhere: store the form exactly as before.
                if key in user_input:
                    values[key] = user_input[key]
            elif _same_value(user_input.get(key), before):
                # Changed elsewhere only: keep that saved value.
                saved = current_data.get(key)
                if saved is not None:
                    values[key] = saved
            elif _same_value(user_input.get(key), now.get(key)):
                # Changed to the same value in both places: no conflict.
                if key in user_input:
                    values[key] = user_input[key]
            else:
                conflicts.append(key)
        return values, conflicts

    def _schema(self, current_data, user_input, number_entities):
        """Build the options form for the given saved values."""
        return vol.Schema(
            {
                vol.Required(
                    "indoor_temp_entity",
                    default=current_data.get("indoor_temp_entity"),
                ): selector(
                    {"entity": {"domain": "sensor", "device_class": "temperature"}}
                ),
                vol.Optional(
                    "indoor_temp_weight_1",
                    default=current_data.get("indoor_temp_weight_1", 1),
                ): selector(
                    {
                        "number": {
                            "min": 0.1,
                            "max": 100,
                            "step": "any",
                            "mode": "box",
                        }
                    }
                ),
                vol.Optional(
                    "indoor_temp_entity_2",
                    description={
                        "suggested_value": current_data.get("indoor_temp_entity_2")
                    },
                ): selector(
                    {"entity": {"domain": "sensor", "device_class": "temperature"}}
                ),
                vol.Optional(
                    "indoor_temp_weight_2",
                    default=current_data.get("indoor_temp_weight_2", 1),
                ): selector(
                    {
                        "number": {
                            "min": 0.1,
                            "max": 100,
                            "step": "any",
                            "mode": "box",
                        }
                    }
                ),
                vol.Optional(
                    "indoor_temp_entity_3",
                    description={
                        "suggested_value": current_data.get("indoor_temp_entity_3")
                    },
                ): selector(
                    {"entity": {"domain": "sensor", "device_class": "temperature"}}
                ),
                vol.Optional(
                    "indoor_temp_weight_3",
                    default=current_data.get("indoor_temp_weight_3", 1),
                ): selector(
                    {
                        "number": {
                            "min": 0.1,
                            "max": 100,
                            "step": "any",
                            "mode": "box",
                        }
                    }
                ),
                # Optional in the schema: weather-only mode may run without
                # own outdoor sensors. Shared validation enforces the rest.
                vol.Optional(
                    "real_outdoor_entity",
                    description={
                        "suggested_value": current_data.get("real_outdoor_entity")
                    },
                ): selector(
                    {"entity": {"domain": "sensor", "device_class": "temperature"}}
                ),
                vol.Optional(
                    OUTDOOR_BACKUP_KEY,
                    description={
                        "suggested_value": current_data.get(OUTDOOR_BACKUP_KEY)
                    },
                ): selector(
                    {"entity": {"domain": "sensor", "device_class": "temperature"}}
                ),
                vol.Optional(
                    "weather_entity",
                    description={"suggested_value": current_data.get("weather_entity")},
                ): selector({"entity": {"domain": "weather"}}),
                vol.Optional(
                    OUTDOOR_MODE_KEY,
                    default=current_data.get(OUTDOOR_MODE_KEY)
                    if current_data.get(OUTDOOR_MODE_KEY) in OUTDOOR_MODES
                    else OUTDOOR_MODE_SENSOR,
                ): selector(
                    {
                        "select": {
                            "options": list(OUTDOOR_MODES),
                            "translation_key": OUTDOOR_MODE_KEY,
                            "mode": "dropdown",
                        }
                    }
                ),
                vol.Optional(
                    OUTDOOR_SENSOR_WEIGHT_KEY,
                    default=current_data.get(OUTDOOR_SENSOR_WEIGHT_KEY, 1),
                ): selector(
                    {
                        "number": {
                            "min": 0.1,
                            "max": 100,
                            "step": "any",
                            "mode": "box",
                        }
                    }
                ),
                vol.Optional(
                    OUTDOOR_WEATHER_WEIGHT_KEY,
                    default=current_data.get(OUTDOOR_WEATHER_WEIGHT_KEY, 1),
                ): selector(
                    {
                        "number": {
                            "min": 0.1,
                            "max": 100,
                            "step": "any",
                            "mode": "box",
                        }
                    }
                ),
                vol.Required(
                    "electricity_price_entity",
                    default=current_data.get(
                        "electricity_price_entity",
                        "sensor.elpris_today",
                    ),
                ): selector({"entity": {"domain": "sensor"}}),
                vol.Required(
                    "price_tomorrow_entity",
                    default=current_data.get(
                        "price_tomorrow_entity",
                        "sensor.elpris_tomorrow",
                    ),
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
                    default=str(current_data.get(NOTIFICATION_COOLDOWN_OPTION, "0")),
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
                vol.Optional(
                    ENABLED,
                    default=current_data.get(ENABLED, False),
                ): selector({"boolean": {}}),
                **(
                    {
                        vol.Optional(
                            TEMPERATURE_ENTITY,
                            description={
                                "suggested_value": current_data.get(TEMPERATURE_ENTITY)
                            },
                        ): selector(
                            {
                                "entity": {
                                    "domain": "sensor",
                                    "device_class": "temperature",
                                }
                            }
                        ),
                        vol.Optional(
                            PRODUCTION_ENTITY,
                            description={
                                "suggested_value": current_data.get(PRODUCTION_ENTITY)
                            },
                        ): selector(
                            {
                                "entity": {
                                    "domain": [
                                        "binary_sensor",
                                        "switch",
                                        "sensor",
                                        "input_boolean",
                                    ]
                                }
                            }
                        ),
                        vol.Optional(
                            PRODUCTION_CHANGE_DRIVEN,
                            default=current_data.get(PRODUCTION_CHANGE_DRIVEN, False),
                        ): selector({"boolean": {}}),
                        vol.Optional(
                            CONTROL_MODE,
                            default=current_data.get(CONTROL_MODE)
                            if current_data.get(CONTROL_MODE) in CONTROL_MODES
                            else CONTROL_BLOCK_ONLY,
                        ): selector(
                            {
                                "select": {
                                    "options": list(CONTROL_MODES),
                                    "translation_key": CONTROL_MODE,
                                    "mode": "dropdown",
                                }
                            }
                        ),
                        vol.Optional(
                            HYGIENE_ENTITY,
                            description={
                                "suggested_value": current_data.get(HYGIENE_ENTITY)
                            },
                        ): selector(
                            {
                                "entity": {
                                    "domain": [
                                        "binary_sensor",
                                        "switch",
                                        "input_boolean",
                                    ]
                                }
                            }
                        ),
                    }
                    if current_data.get(ENABLED)
                    or (user_input and user_input.get(ENABLED))
                    else {}
                ),
            }
        )

    def _validate_entities(self, user_input):
        """Validate that entities exist and are available."""
        errors = validate_sensor_fields(self.hass, user_input)
        errors.update(validate_hot_water_options(self.hass, user_input))

        # Restrict notification preferences to recognized selection values.
        level = user_input.get(NOTIFICATION_LEVEL_OPTION, "all")
        if level not in NOTIFICATION_LEVELS:
            errors[NOTIFICATION_LEVEL_OPTION] = "invalid_notification_setting"

        cooldown = user_input.get(NOTIFICATION_COOLDOWN_OPTION, "0")
        if str(cooldown) not in {str(value) for value in NOTIFICATION_COOLDOWN_CHOICES}:
            errors[NOTIFICATION_COOLDOWN_OPTION] = "invalid_notification_setting"

        # Optional additional indoor sensors and weights.
        seen_indoor = (
            {user_input["indoor_temp_entity"]}
            if user_input.get("indoor_temp_entity")
            else set()
        )
        for key in INDOOR_KEYS[1:]:
            extra_indoor = user_input.get(key)
            if not extra_indoor:
                continue
            if not self._entity_exists(extra_indoor):
                errors[key] = "entity_not_found"
            elif extra_indoor in seen_indoor:
                errors[key] = "duplicate_indoor_sensor"
            else:
                seen_indoor.add(extra_indoor)

        for weight_key in (
            *INDOOR_WEIGHT_KEYS,
            OUTDOOR_SENSOR_WEIGHT_KEY,
            OUTDOOR_WEATHER_WEIGHT_KEY,
        ):
            if weight_key in user_input and user_input[weight_key] is not None:
                weight = safe_float(user_input[weight_key])
                if weight is None or weight <= 0:
                    errors[weight_key] = "invalid_weight"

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
