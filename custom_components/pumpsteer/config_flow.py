import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.selector import selector
from homeassistant.util import dt as dt_util

from .options_flow import PumpSteerOptionsFlowHandler
from .sensor import PumpSteerSensor
from .weather_display import current_weather_temperature

DOMAIN = "pumpsteer"


class PumpSteerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PumpSteer."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial setup step."""
        errors = {}
        if user_input is not None:
            errors = self._validate_entities(user_input)
            if not errors:
                return self.async_create_entry(title="PumpSteer", data=user_input)

        sensors = sorted(
            self.hass.states.async_all("sensor"), key=lambda s: s.entity_id
        )
        temperatures = [
            state
            for state in sensors
            if state.attributes.get("device_class") == "temperature"
            and not state.attributes.get("display_only")
            and self._entity_available(state.entity_id)
        ]
        indoor = self._temperature_suggestion(temperatures, ("indoor", "inne", "room"))
        outdoor = self._temperature_suggestion(
            temperatures, ("outdoor", "outside", "ute")
        )
        price = next(
            (state for state in sensors if self._valid_today(state)),
            None,
        )
        suggestions = {
            "indoor_temp_entity": indoor,
            "real_outdoor_entity": outdoor,
            "electricity_price_entity": price,
        }
        temperature_selector = {
            "entity": {"domain": "sensor", "device_class": "temperature"}
        }
        fields = {}
        for field, selected in suggestions.items():
            value = (user_input or {}).get(
                field, selected.entity_id if selected and user_input is None else None
            )
            marker = vol.Optional if field == "real_outdoor_entity" else vol.Required
            fields[marker(field, description={"suggested_value": value})] = selector(
                {"entity": {"domain": "sensor"}}
                if field == "electricity_price_entity"
                else temperature_selector
            )
        for field, domain in (
            ("price_tomorrow_entity", "sensor"),
            ("weather_entity", "weather"),
            ("display_weather_entity", "weather"),
        ):
            fields[
                vol.Optional(
                    field,
                    description={"suggested_value": (user_input or {}).get(field)},
                )
            ] = selector({"entity": {"domain": domain}})

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={
                "indoor": self._describe_temperature(indoor),
                "outdoor": self._describe_temperature(outdoor),
                "price": self._describe(price, str(price.state)) if price else "—",
            },
        )

    @staticmethod
    def _temperature_suggestion(states, keywords):
        for state in states:
            text = (
                f"{state.entity_id} {state.attributes.get('friendly_name', '')}".lower()
            )
            words = text.replace(".", " ").replace("_", " ").replace("-", " ").split()
            if any(word.startswith(keywords) for word in words):
                return state
        return None

    @staticmethod
    def _describe(state, value):
        name = state.attributes.get("friendly_name") or state.entity_id
        unit = state.attributes.get("unit_of_measurement") or ""
        return f"{name} ({value} {unit})".replace(" )", ")")

    @classmethod
    def _describe_temperature(cls, state):
        return cls._describe(state, state.state) if state else "—"

    @staticmethod
    def _valid_today(state):
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        return PumpSteerSensor.valid_today_prices(state.attributes, dt_util.now())

    def _validate_entities(self, user_input: dict) -> dict:
        """Validate selected entities."""
        errors = {}

        required_fields = (
            "indoor_temp_entity",
            "electricity_price_entity",
        )

        for field in required_fields:
            entity_id = user_input.get(field)
            if not entity_id:
                errors[field] = "required"
                continue
            if not self._entity_exists(entity_id):
                errors[field] = "entity_not_found"
                continue
            if not self._entity_available(entity_id):
                errors[field] = "entity_unavailable"

        outdoor = user_input.get("real_outdoor_entity")
        display_weather = user_input.get("display_weather_entity")
        if outdoor:
            if not outdoor.startswith("sensor.") or not self._entity_exists(outdoor):
                errors["real_outdoor_entity"] = "entity_not_found"
            elif self.hass.states.get(outdoor).attributes.get("display_only"):
                errors["real_outdoor_entity"] = "physical_outdoor_required"
            elif not self._entity_available(outdoor):
                errors["real_outdoor_entity"] = "entity_unavailable"
            if display_weather:
                errors["display_weather_entity"] = "choose_one_outdoor_source"
        elif not display_weather:
            errors["real_outdoor_entity"] = "required"
        else:
            weather_state = self.hass.states.get(display_weather)
            if current_weather_temperature(weather_state, dt_util.now()) is None:
                errors["display_weather_entity"] = "invalid_weather_temperature"

        price = user_input.get("electricity_price_entity")
        if price and "electricity_price_entity" not in errors:
            if not self._valid_today(self.hass.states.get(price)):
                errors["electricity_price_entity"] = "invalid_today_prices"

        for field in ("price_tomorrow_entity", "weather_entity"):
            entity_id = user_input.get(field)
            if entity_id and not self._entity_exists(entity_id):
                errors[field] = "entity_not_found"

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
