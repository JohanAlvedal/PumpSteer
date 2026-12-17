"""Check free editing, save-time validation and the searchable sensor picker."""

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
  hot_water_enabled: false, hot_water_temperature_entity: "", hot_water_production_entity: "",
  hot_water_production_change_driven: false, hot_water_hygiene_entity: "",
};
const stored = { a: { ...base }, b: { ...base, indoor_temp_weight_1: 3 } };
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
    "sensor.outdoor": { entity_id: "sensor.outdoor", state: "unavailable", attributes: { device_class: "temperature", unit_of_measurement: "°C" } },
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

  // Clearing a weight before typing a new one shows no error and no rebuild.
  const writes = fullWrites;
  type("indoor_temp_weight_1", "");
  assert.deepEqual(panel._sourceFieldErrors, {});
  assert.match(panel._sourceStatus("indoor_temp_weight_1"), /Ändrat – kontrolleras när du sparar/);
  type("indoor_temp_weight_1", "2,");
  type("indoor_temp_weight_1", "2,5");
  panel._renderSources(); // a Home Assistant update arrives while typing
  assert.equal(fullWrites, writes, "edits never rebuild the form");
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, "2,5", "background updates keep the draft");
  assert.equal(panel._sourceDirty(), true);

  // Settings -> Debug -> Settings keeps the unsaved edit without reloading.
  const loads = calls.length;
  await panel._onClick({ composedPath: () => [{ dataset: { action: "view", value: "debug" } }] });
  await panel._onClick({ composedPath: () => [{ dataset: { action: "view", value: "sources" } }] });
  assert.equal(calls.length, loads);
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, "2,5");

  // Saving checks every field first; invalid input is never sent.
  type("indoor_temp_weight_2", "abc");
  type("indoor_temp_entity", "");
  await panel._saveSourceConfig();
  assert.equal(saves().length, 0);
  assert.equal(panel._sourceFieldErrors.indoor_temp_weight_2, "invalid_weight");
  assert.equal(panel._sourceFieldErrors.indoor_temp_entity, "required");
  assert.match(panel._sourceError, /Inget har sparats/);
  assert.match(panel._sourceStatus("indoor_temp_weight_2"), /mellan 0,1 och 100/);
  type("indoor_temp_weight_2", "1");
  assert.equal(panel._sourceFieldErrors.indoor_temp_weight_2, undefined, "editing clears that field's error");
  assert.equal(panel._sourceFieldErrors.indoor_temp_entity, "required", "other errors stay");

  // Searchable picker: friendly name, entity_id fragments, and manual entry.
  assert.deepEqual(panel._pickerMatches("indoor_temp_entity", "vardag").map((s) => s.entity_id), ["sensor.indoor"]);
  assert.deepEqual(panel._pickerMatches("indoor_temp_entity", "bedr").map((s) => s.entity_id), ["sensor.bedroom"]);
  assert.deepEqual(panel._pickerMatches("indoor_temp_entity", "rum temp").map((s) => s.entity_id), ["sensor.indoor"]);
  type("indoor_temp_entity", "sensor.new_probe", true); // typed or pasted, not suggested
  backendErrors = { indoor_temp_entity: "entity_not_found" };
  await panel._saveSourceConfig();
  assert.equal(saves().length, 1, "a well-formed manual entity goes to backend validation");
  assert.equal(saves()[0].values.indoor_temp_weight_1, 2.5, "decimal comma is normalized");
  assert.equal(saves()[0].values.real_outdoor_entity, "sensor.outdoor", "an unavailable sensor is kept");
  assert.equal(panel._sourceFieldErrors.indoor_temp_entity, "entity_not_found");
  assert.equal(panel._sourceDraft.indoor_temp_entity, "sensor.new_probe", "the user's entry is kept");

  // Picking a suggestion and clearing an optional field.
  panel._pickEntity("indoor_temp_entity", "sensor.bedroom");
  assert.equal(panel._sourceDraft.indoor_temp_entity, "sensor.bedroom");
  panel._pickEntity("indoor_temp_entity_2", "sensor.indoor");
  await panel._onClick({ composedPath: () => [{ dataset: { action: "picker-clear", key: "indoor_temp_entity_2" } }] });
  assert.equal(panel._sourceDraft.indoor_temp_entity_2, "");

  // Unsaved edits survive a switch to another instance and back.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "entry", value: "1" } }] });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, 3, "instance B shows its own values");
  await panel._onClick({ composedPath: () => [{ dataset: { action: "entry", value: "0" } }] });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, "2,5");
  assert.equal(panel._sourceDraft.indoor_temp_entity, "sensor.bedroom");
  assert.match(panel._sourceFeedback, /osparade ändringar/);

  // Cancel returns to the last saved values and forgets the stash.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "sources-reset" } }] });
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, 1);
  assert.equal(panel._sourceDirty(), false);
  assert.equal(panel._sourceStash.a, undefined);

  // A valid save succeeds and stores the normalized number.
  backendErrors = null;
  type("indoor_temp_weight_1", " 2,5 ");
  await panel._saveSourceConfig();
  assert.equal(stored.a.indoor_temp_weight_1, 2.5);
  assert.equal(panel._sourceDirty(), false);
  assert.deepEqual(panel._sourceFieldErrors, {});

  // Weighting preview: 1 and 3 give 25 % and 75 %; an unavailable sensor is
  // left out and the rest is shared out again. Nothing is sent or saved.
  panel._hass.language = "sv";
  const before = calls.length;
  assert.equal(panel._weightPreview().multiple, false);
  type("indoor_temp_entity_2", "sensor.bedroom", true);
  type("indoor_temp_weight_1", "1");
  type("indoor_temp_weight_2", "3");
  let preview = panel._weightPreview();
  assert.deepEqual(preview.rows.map((r) => Math.round(r.share * 100)), [25, 75]);
  assert.equal(preview.temperature, 0.25 * 21 + 0.75 * 20);
  assert.match(panel._weightPreviewHtml(), /25 %.*75 %/s);
  assert.match(panel._weightPreviewHtml(), /Vikterna behöver inte summera till 100/);
  panel._hass.states["sensor.bedroom"] = { ...panel._hass.states["sensor.bedroom"], state: "unavailable" };
  preview = panel._weightPreview();
  assert.deepEqual(preview.rows.map((r) => r.share), [1, null]);
  assert.equal(preview.temperature, 21);
  assert.match(panel._weightPreviewHtml(), /räknas bort – inget giltigt värde/);
  assert.equal(calls.length, before, "the preview never calls the backend");
  await panel._onClick({ composedPath: () => [{ dataset: { action: "sources-reset" } }] });

  // English texts and a well-formed but wrong entity_id format.
  panel._hass.language = "en";
  type("weather_entity", "not an id");
  await panel._saveSourceConfig();
  assert.equal(panel._sourceFieldErrors.weather_entity, "invalid_entity_id");
  assert.match(panel._sourceError, /Nothing was saved/);
})().catch((err) => { console.error(err); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_settings_free_editing_and_save_validation():
    result = subprocess.run(
        ["node", "-e", NODE_CHECK, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
