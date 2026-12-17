"""Check the outdoor temperature source mode, suggestion and preview in the panel."""

import shutil
import subprocess
from pathlib import Path

import pytest

PANEL = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "pumpsteer"
    / "frontend"
    / "pumpsteer-panel.js"
)

NODE_CHECK = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
let fullWrites = 0;
global.HTMLElement = class {
  attachShadow() {
    let html = "";
    this.shadowRoot = {
      get innerHTML() { return html; },
      set innerHTML(v) { html = v; fullWrites += 1; },
      addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; },
    };
    return this.shadowRoot;
  }
  addEventListener() {}
};
const components = new Map();
global.customElements = { get: (n) => components.get(n), define: (n, k) => components.set(n, k) };
global.requestAnimationFrame = () => 1;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"));

const base = {
  indoor_temp_entity: "sensor.indoor", indoor_temp_weight_1: 1,
  indoor_temp_entity_2: "", indoor_temp_weight_2: 1, indoor_temp_entity_3: "", indoor_temp_weight_3: 1,
  real_outdoor_entity: "sensor.outdoor", outdoor_temp_entity_2: "",
  electricity_price_entity: "sensor.price", price_tomorrow_entity: "sensor.price", weather_entity: "",
  notify_service: "", notification_level: "all", notification_cooldown_minutes: "60",
  ohmigo_entity: "", ohmigo_relay_entity: "", ohmigo_interval_minutes: 5,
  modbus_service: "", modbus_payload_template: "", modbus_interval_minutes: 5,
  savings_kwh_per_c_hour: 0.3, show_panel: true,
  outdoor_source_mode: "sensor", outdoor_sensor_weight: 1, outdoor_weather_weight: 1,
  hot_water_enabled: false, hot_water_temperature_entity: "", hot_water_production_entity: "",
  hot_water_production_change_driven: false, hot_water_hygiene_entity: "",
};
const stored = { a: { ...base, real_outdoor_entity: "" }, b: { ...base } };
const calls = [];
let backendErrors = null;
const panel = new (components.get("pumpsteer-panel"))();
panel._entries = [{ entry_id: "a", title: "A", entities: {} }, { entry_id: "b", title: "B", entities: {} }];
panel._scheduleRender = () => {};
panel._hass = {
  language: "sv", user: { is_admin: true },
  states: {
    "sensor.indoor": { entity_id: "sensor.indoor", state: "21", attributes: { device_class: "temperature", unit_of_measurement: "°C", friendly_name: "Vardagsrum temperatur" } },
    "sensor.bedroom": { entity_id: "sensor.bedroom", state: "20", attributes: { device_class: "temperature", unit_of_measurement: "°C", friendly_name: "Sovrum" } },
    "sensor.outdoor": { entity_id: "sensor.outdoor", state: "-3.0", attributes: { device_class: "temperature", unit_of_measurement: "°C", friendly_name: "Ute" } },
    "weather.home": { entity_id: "weather.home", state: "cloudy", attributes: { temperature: 1.0, temperature_unit: "°C", friendly_name: "Hem" } },
    "sensor.price": { entity_id: "sensor.price", state: "1", attributes: { today: [1], tomorrow: [1] } },
  },
  callWS: async (msg) => {
    calls.push(msg);
    if (msg.type === "pumpsteer/config/get") return { values: { ...stored[msg.entry_id] } };
    if (msg.type === "pumpsteer/config/save") {
      if (backendErrors) return { errors: backendErrors };
      stored[msg.entry_id] = { ...msg.values };
      return { success: true, values: { ...msg.values } };
    }
    throw new Error(msg.type);
  },
};
const type = (key, value, picker = false) => panel._onInput({
  type: "input",
  composedPath: () => [{ dataset: picker ? { source: key, picker: key } : { source: key }, value, type: "text" }],
});
const saves = () => calls.filter((c) => c.type === "pumpsteer/config/save");

(async () => {
  panel._view = "sources";
  await panel._loadSourceConfig();
  panel._renderSources();
  const select = (key, value) => panel._onInput({
    type: "change",
    composedPath: () => [{ dataset: { source: key }, value, type: "select-one" }],
  });

  // Existing config keeps sensor mode; no preview and no suggestion yet.
  assert.equal(panel._outdoorMode(), "sensor");
  assert.equal(panel._outdoorPreviewHtml(), "");
  assert.equal(panel._outdoorSuggestHtml(), "");
  assert.equal(panel._sourceRequired("real_outdoor_entity"), true);
  assert.equal(panel._sourceRequired("weather_entity"), false);

  // New configuration: weather chosen, no own sensor -> suggestion, nothing saved.
  type("weather_entity", "weather.home", true);
  assert.match(panel._outdoorSuggestHtml(), /Använd väderprognosens temperatur/);
  assert.match(panel._outdoorSuggestHtml(), /1,0 °C/);
  assert.equal(saves().length, 0);
  await panel._onClick({ composedPath: () => [{ dataset: { action: "outdoor-use-weather" } }] });
  assert.equal(panel._sourceDraft.outdoor_source_mode, "weather");
  assert.equal(panel._sourceRequired("real_outdoor_entity"), false);
  assert.equal(panel._sourceRequired("weather_entity"), true);
  assert.equal(panel._outdoorSuggestHtml(), "");
  const weatherOnly = panel._outdoorPreviewHtml();
  assert.match(weatherOnly, /Ingen egen utomhusgivare är vald som reserv/);
  assert.match(weatherOnly, /Beräknad utomhustemperatur \(förhandsvisning\): <strong>1,0 °C/);
  assert.equal(saves().length, 0, "the suggestion only changes the draft");

  // Weather only without own sensor saves without errors.
  await panel._saveSourceConfig();
  assert.deepEqual(panel._sourceFieldErrors, {});
  assert.equal(stored.a.outdoor_source_mode, "weather");
  assert.equal(stored.a.real_outdoor_entity, "");

  // Weighted: own sensor + weather with 1 and 3 -> 25/75 and difference shown.
  select("outdoor_source_mode", "weighted");
  type("real_outdoor_entity", "sensor.outdoor", true);
  type("outdoor_weather_weight", "3");
  let preview = panel._outdoorPreview();
  assert.equal(preview.ownShare, 0.25);
  assert.equal(preview.weatherShare, 0.75);
  assert.equal(preview.temperature, 0.25 * -3 + 0.75 * 1);
  assert.equal(preview.diff, 4);
  assert.match(panel._outdoorPreviewHtml(), /Skillnad väder – egen givare:<\/strong> \+4,0 °C/);

  // Weather unavailable -> own sensor gets 100 %.
  panel._hass.states["weather.home"].state = "unavailable";
  preview = panel._outdoorPreview();
  assert.equal(preview.ownShare, 1);
  assert.equal(preview.weatherShare, null);
  panel._hass.states["weather.home"].state = "cloudy";

  // Save-time checks: weight range, weather required, backup requires primary.
  type("outdoor_weather_weight", "0");
  type("weather_entity", "", true);
  await panel._saveSourceConfig();
  assert.equal(panel._sourceFieldErrors.outdoor_weather_weight, "invalid_weight");
  assert.equal(panel._sourceFieldErrors.weather_entity, "required_for_outdoor_mode");
  type("outdoor_weather_weight", "2,5");
  type("weather_entity", "weather.home", true);
  type("real_outdoor_entity", "", true);
  type("outdoor_temp_entity_2", "sensor.outdoor", true);
  await panel._saveSourceConfig();
  assert.equal(panel._sourceFieldErrors.real_outdoor_entity, "required");
  assert.equal(panel._sourceFieldErrors.outdoor_temp_entity_2, "backup_requires_primary");
  type("real_outdoor_entity", "sensor.outdoor", true);
  type("outdoor_temp_entity_2", "", true);
  await panel._saveSourceConfig();
  assert.deepEqual(panel._sourceFieldErrors, {});
  assert.equal(stored.a.outdoor_weather_weight, 2.5, "decimal comma is normalized");

  // English texts.
  panel._hass.language = "en";
  assert.match(panel._outdoorPreviewHtml(), /Outdoor temperature – preview/);
  assert.match(panel._sourceStatus("outdoor_source_mode"), /Weighted combination/);
})().catch((err) => { console.error(err); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_outdoor_source_mode_suggestion_and_preview():
    result = subprocess.run(
        ["node", "-e", NODE_CHECK, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
