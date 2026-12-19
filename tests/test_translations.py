"""Every field and error the setup and options dialogs can show is translated."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.pumpsteer import config_flow, options_flow
from custom_components.pumpsteer.hot_water.const import CONTROL_MODES
from custom_components.pumpsteer.outdoor_temperature import OUTDOOR_MODES

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "pumpsteer"
FILES = {
    "strings": ROOT / "strings.json",
    "en": ROOT / "translations" / "en.json",
    "sv": ROOT / "translations" / "sv.json",
}

# Error codes the dialogs can return (config_flow._validate_entities,
# options_flow._validate_entities with sensor_config and hot_water.config,
# and the options flow's own concurrent_change / unknown).
CONFIG_ERRORS = {
    "required",
    "entity_not_found",
    "entity_unavailable",
    "required_for_outdoor_mode",
    "invalid_outdoor_mode",
}
OPTIONS_ERRORS = {
    "required",
    "entity_not_found",
    "entity_unavailable",
    "unsupported_unit",
    "invalid_domain",
    "duplicate_outdoor_sensor",
    "duplicate_indoor_sensor",
    "backup_requires_primary",
    "invalid_weight",
    "invalid_notification_setting",
    "invalid_outdoor_mode",
    "required_for_outdoor_mode",
    "invalid_control_mode",
    "concurrent_change",
    "unknown",
}
_UNDEFINED = object()


class _Marker:
    """Minimal voluptuous marker; the shared stubs reduce markers to strings."""

    def __init__(self, schema, default=_UNDEFINED, description=None):
        self.schema = schema

    def __str__(self):
        return str(self.schema)

    def __hash__(self):
        return hash(self.schema)

    def __eq__(self, other):
        return str(self) == str(other)


_VOL = SimpleNamespace(
    UNDEFINED=_UNDEFINED,
    Schema=lambda schema: SimpleNamespace(schema=schema),
    Required=_Marker,
    Optional=_Marker,
)


def _load(name):
    return json.loads(FILES[name].read_text(encoding="utf-8"))


def _flat(data, prefix=""):
    out = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out.update(_flat(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


def _options_fields(monkeypatch):
    monkeypatch.setattr(options_flow, "vol", _VOL)
    flow = options_flow.PumpSteerOptionsFlowHandler()
    fields = set()
    for enabled in (False, True):
        schema = flow._schema({"hot_water_enabled": enabled}, None, [])
        fields |= {str(marker) for marker in schema.schema}
    return fields


def _config_fields(monkeypatch):
    monkeypatch.setattr(config_flow, "vol", _VOL)
    flow = config_flow.PumpSteerConfigFlow()
    flow.async_show_form = lambda **kwargs: kwargs
    form = asyncio.run(flow.async_step_user(None))
    return {str(marker) for marker in form["data_schema"].schema}


@pytest.mark.parametrize("name", FILES)
def test_every_dialog_field_has_a_label(monkeypatch, name):
    data = _load(name)
    config_labels = data["config"]["step"]["user"]["data"]
    options_labels = data["options"]["step"]["init"]["data"]
    assert _config_fields(monkeypatch) - set(config_labels) == set()
    assert _options_fields(monkeypatch) - set(options_labels) == set()


@pytest.mark.parametrize("name", FILES)
def test_every_dialog_error_is_translated(name):
    data = _load(name)
    assert CONFIG_ERRORS - set(data["config"]["error"]) == set()
    assert OPTIONS_ERRORS - set(data["options"]["error"]) == set()


@pytest.mark.parametrize("name", FILES)
def test_select_options_are_translated(name):
    selector = _load(name)["selector"]
    assert set(selector["outdoor_source_mode"]["options"]) == set(OUTDOOR_MODES)
    assert set(selector["hot_water_control_mode"]["options"]) == set(CONTROL_MODES)


def test_swedish_and_english_translations_have_the_same_keys():
    english = set(_flat(_load("en")))
    swedish = set(_flat(_load("sv")))
    assert english - swedish == set()
    assert swedish - english == set()


def test_english_translation_matches_strings_json():
    """strings.json may keep unused legacy keys, but never lack an English key."""
    assert set(_flat(_load("en"))) - set(_flat(_load("strings"))) == set()


def test_translation_values_are_non_empty_text():
    for name in FILES:
        for key, value in _flat(_load(name)).items():
            assert isinstance(value, str) and value.strip(), (name, key)
