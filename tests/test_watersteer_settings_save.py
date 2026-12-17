"""WaterSteer and PumpSteer settings are saved separately and never overwrite each other."""

import sys
import types
from types import SimpleNamespace

import pytest

# The panel module needs a few Home Assistant frontend modules that the shared
# stubs do not provide. Decorators are identity functions here, so handlers
# can be called directly.
_components = sys.modules["homeassistant.components"]
for _name in ("frontend", "panel_custom", "websocket_api", "http"):
    _module = sys.modules.setdefault(
        f"homeassistant.components.{_name}",
        types.ModuleType(f"homeassistant.components.{_name}"),
    )
    if not hasattr(_components, _name):
        setattr(_components, _name, _module)
_ws = sys.modules["homeassistant.components.websocket_api"]
if not hasattr(_ws, "websocket_command"):
    _ws.websocket_command = lambda schema: lambda func: func
    _ws.require_admin = lambda func: func
    _ws.async_register_command = lambda hass, handler: None
_http = sys.modules["homeassistant.components.http"]
if not hasattr(_http, "StaticPathConfig"):
    _http.StaticPathConfig = lambda *args, **kwargs: None

from custom_components.pumpsteer import options_flow  # noqa: E402
from custom_components.pumpsteer import panel  # noqa: E402
from custom_components.pumpsteer.const import DOMAIN  # noqa: E402
from custom_components.pumpsteer.panel_options import (  # noqa: E402
    DEFAULTS,
    HOT_WATER_DEFAULTS,
    configured_hot_water_options,
    configured_options,
)


def _state(value, unit=None, **attrs):
    if unit is not None:
        attrs["unit_of_measurement"] = unit
    return SimpleNamespace(state=value, attributes=attrs)


STATES = {
    "sensor.indoor": _state("21", "°C", device_class="temperature"),
    "sensor.outdoor": _state("-2", "°C", device_class="temperature"),
    "sensor.price": _state("1.5", "SEK/kWh", today=[1, 2], tomorrow=[2, 3]),
    "weather.home": _state("sunny"),
    "sensor.tank": _state("52", "°C"),
    "sensor.dhw_power": _state("0", "W"),
}

PUMPSTEER = {
    **DEFAULTS,
    "indoor_temp_entity": "sensor.indoor",
    "real_outdoor_entity": "sensor.outdoor",
    "electricity_price_entity": "sensor.price",
    "price_tomorrow_entity": "sensor.price",
    "weather_entity": "weather.home",
}

WATERSTEER = {
    **HOT_WATER_DEFAULTS,
    "hot_water_enabled": True,
    "hot_water_temperature_entity": "sensor.tank",
    "hot_water_production_entity": "sensor.dhw_power",
}


class _Entries:
    def __init__(self, entry):
        self.entry = entry
        self.updates = 0

    def async_get_entry(self, entry_id):
        return self.entry if entry_id == self.entry.entry_id else None

    def async_update_entry(self, entry, options):
        self.updates += 1
        entry.options = dict(options)


class _Connection:
    def __init__(self):
        self.results = []
        self.errors = []

    def send_result(self, msg_id, result):
        self.results.append(result)

    def send_error(self, msg_id, code, message):
        self.errors.append(code)


def _setup(extra=None):
    entry = SimpleNamespace(
        entry_id="one",
        domain=DOMAIN,
        data={},
        options={**PUMPSTEER, **WATERSTEER, "future_option": 7, **(extra or {})},
    )
    hass = SimpleNamespace(
        states=SimpleNamespace(get=STATES.get),
        config_entries=_Entries(entry),
    )
    return hass, entry


def _save(handler, hass, expected, values):
    connection = _Connection()
    handler(
        hass,
        connection,
        {"id": 1, "entry_id": "one", "expected": expected, "values": values},
    )
    return connection


def test_watersteer_save_changes_only_watersteer_options():
    hass, entry = _setup()
    before = dict(entry.options)
    values = {**WATERSTEER, "hot_water_control_mode": "block_and_extra"}
    connection = _save(panel._ws_hot_water_config_save, hass, WATERSTEER, values)
    assert connection.results[-1]["success"] is True
    assert entry.options["hot_water_control_mode"] == "block_and_extra"
    changed = {key for key in entry.options if entry.options[key] != before[key]}
    assert changed == {"hot_water_control_mode"}
    assert entry.options["future_option"] == 7


def test_pumpsteer_save_keeps_watersteer_options():
    hass, entry = _setup()
    values = {**PUMPSTEER, "weather_entity": ""}
    connection = _save(panel._ws_config_save, hass, PUMPSTEER, values)
    assert connection.results[-1]["success"] is True
    assert entry.options["weather_entity"] == ""
    assert configured_hot_water_options(entry) == WATERSTEER
    assert entry.options["future_option"] == 7


@pytest.mark.parametrize(
    ("handler", "fields"),
    [
        (panel._ws_hot_water_config_save, WATERSTEER),
        (panel._ws_config_save, PUMPSTEER),
    ],
)
def test_each_command_accepts_only_its_own_fields(handler, fields):
    hass, entry = _setup()
    before = dict(entry.options)
    other = {**fields, "indoor_temp_entity": "sensor.indoor", "hot_water_enabled": True}
    connection = _save(handler, hass, other, other)
    assert connection.errors == ["invalid_fields"]
    assert entry.options == before


def test_concurrent_saves_of_both_forms_do_not_overwrite_each_other():
    hass, entry = _setup()
    # Both forms were opened with the same saved values.
    ws_expected = configured_hot_water_options(entry)
    ps_expected = configured_options(entry)
    _save(
        panel._ws_config_save,
        hass,
        ps_expected,
        {**ps_expected, "weather_entity": ""},
    )
    # The WaterSteer form is still current: the PumpSteer save did not touch it.
    connection = _save(
        panel._ws_hot_water_config_save,
        hass,
        ws_expected,
        {**ws_expected, "hot_water_production_change_driven": True},
    )
    assert connection.results[-1]["success"] is True
    assert entry.options["weather_entity"] == ""
    assert entry.options["hot_water_production_change_driven"] is True
    # And the other way round.
    connection = _save(
        panel._ws_config_save,
        hass,
        {**ps_expected, "weather_entity": ""},
        {**ps_expected, "weather_entity": "weather.home"},
    )
    assert connection.results[-1]["success"] is True
    assert entry.options["hot_water_production_change_driven"] is True


def test_stale_watersteer_form_is_rejected_without_writing():
    hass, entry = _setup()
    stale = {**WATERSTEER, "hot_water_control_mode": "direct_on_off"}
    before = dict(entry.options)
    connection = _save(panel._ws_hot_water_config_save, hass, stale, WATERSTEER)
    assert connection.results[-1]["conflict"] is True
    assert connection.results[-1]["values"] == WATERSTEER
    assert entry.options == before
    assert hass.config_entries.updates == 0


def test_invalid_watersteer_values_are_stopped_at_save():
    hass, entry = _setup()
    before = dict(entry.options)
    values = {**WATERSTEER, "hot_water_temperature_entity": "sensor.missing"}
    connection = _save(panel._ws_hot_water_config_save, hass, WATERSTEER, values)
    assert connection.results[-1]["errors"] == {
        "hot_water_temperature_entity": "entity_not_found"
    }
    assert entry.options == before


# ── Home Assistant options dialog ────────────────────────────────────────────

_UNDEFINED = object()


class _Marker:
    def __init__(self, key, default=_UNDEFINED, suggested=None):
        self.key = key
        self.default = default if default is _UNDEFINED else (lambda: default)
        self.description = {"suggested_value": suggested}

    def __str__(self):
        return self.key


def _dialog(monkeypatch, entry):
    """An options flow whose form shows three fields of the given entry."""
    monkeypatch.setattr(
        options_flow, "vol", SimpleNamespace(UNDEFINED=_UNDEFINED), raising=False
    )
    flow = options_flow.PumpSteerOptionsFlowHandler()
    flow.config_entry = entry
    flow.hass = SimpleNamespace(states=SimpleNamespace(async_all=lambda domain: []))
    flow._validate_entities = lambda values: {}
    flow.async_show_form = lambda **kwargs: {"type": "form", **kwargs}
    flow.async_create_entry = lambda title, data: {"type": "create_entry", "data": data}

    def schema(current, user_input, numbers):
        return SimpleNamespace(
            schema=[
                _Marker(
                    "indoor_temp_entity", default=current.get("indoor_temp_entity")
                ),
                _Marker(
                    "electricity_price_entity",
                    default=current.get("electricity_price_entity"),
                ),
                _Marker("weather_entity", suggested=current.get("weather_entity")),
            ]
        )

    flow._schema = schema
    return flow


def _run(coro):
    import asyncio

    return asyncio.run(coro)


def _entry():
    return SimpleNamespace(
        data={},
        options={
            "indoor_temp_entity": "sensor.indoor",
            "electricity_price_entity": "sensor.price",
            "weather_entity": "weather.home",
            "hot_water_enabled": True,
            "hot_water_temperature_entity": "sensor.tank",
        },
    )


def test_options_dialog_keeps_values_saved_elsewhere_meanwhile(monkeypatch):
    entry = _entry()
    flow = _dialog(monkeypatch, entry)
    assert _run(flow.async_step_init())["type"] == "form"
    # While the dialog is open the panel saves a new weather entity and WaterSteer.
    entry.options = {
        **entry.options,
        "weather_entity": "weather.other",
        "hot_water_temperature_entity": "sensor.tank2",
    }
    result = _run(
        flow.async_step_init(
            {
                "indoor_temp_entity": "sensor.indoor_2",
                "electricity_price_entity": "sensor.price",
                "weather_entity": "weather.home",
            }
        )
    )
    assert result["type"] == "create_entry"
    assert result["data"] == {
        "indoor_temp_entity": "sensor.indoor_2",
        "electricity_price_entity": "sensor.price",
        "weather_entity": "weather.other",
        "hot_water_enabled": True,
        "hot_water_temperature_entity": "sensor.tank2",
    }


def test_options_dialog_reports_a_field_changed_in_both_places(monkeypatch):
    entry = _entry()
    flow = _dialog(monkeypatch, entry)
    _run(flow.async_step_init())
    entry.options = {**entry.options, "weather_entity": "weather.other"}
    before = dict(entry.options)
    submitted = {
        "indoor_temp_entity": "sensor.indoor",
        "electricity_price_entity": "sensor.price",
        "weather_entity": "weather.third",
    }
    result = _run(flow.async_step_init(submitted))
    assert result["type"] == "form"
    assert result["errors"] == {"base": "concurrent_change"}
    assert entry.options == before
    # The re-shown form carries the current values; submitting again works.
    result = _run(flow.async_step_init(submitted))
    assert result["type"] == "create_entry"
    assert result["data"]["weather_entity"] == "weather.third"


def test_options_dialog_without_concurrent_change_saves_the_form(monkeypatch):
    entry = _entry()
    flow = _dialog(monkeypatch, entry)
    _run(flow.async_step_init())
    # A cleared optional field is left out, exactly as before.
    result = _run(
        flow.async_step_init(
            {
                "indoor_temp_entity": "sensor.indoor",
                "electricity_price_entity": "sensor.price2",
            }
        )
    )
    assert result["data"] == {
        "indoor_temp_entity": "sensor.indoor",
        "electricity_price_entity": "sensor.price2",
        "hot_water_enabled": True,
        "hot_water_temperature_entity": "sensor.tank",
    }
