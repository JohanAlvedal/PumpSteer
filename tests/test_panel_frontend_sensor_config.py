"""Check that the sensor frontend renders safely without external UI dependencies."""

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

NODE_SMOKE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
global.HTMLElement = class {
  attachShadow() {
    this.shadowRoot = { addEventListener() {}, querySelector() { return null; } };
    return this.shadowRoot;
  }
  addEventListener() {}
};
const components = new Map();
global.customElements = {
  get: (name) => components.get(name),
  define: (name, klass) => components.set(name, klass),
};
global.requestAnimationFrame = () => 1;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"));

(async () => {
  const panel = new (components.get("pumpsteer-panel"))();
  const values = {
    indoor_temp_entity: "sensor.indoor",
    indoor_temp_entity_2: "",
    indoor_temp_entity_3: "",
    indoor_temp_weight_1: 1,
    indoor_temp_weight_2: 1,
    indoor_temp_weight_3: 1,
    outdoor_temp_entity_2: "",
    real_outdoor_entity: "sensor.outdoor",
    electricity_price_entity: "sensor.price",
    price_tomorrow_entity: "sensor.price",
    weather_entity: "weather.home",
    notify_service: "",
    notification_level: "all",
    notification_cooldown_minutes: "0",
    ohmigo_entity: "",
    ohmigo_relay_entity: "",
    ohmigo_interval_minutes: 5,
    modbus_service: "",
    modbus_payload_template: "",
    modbus_interval_minutes: 5,
    savings_kwh_per_c_hour: 0.07,
    show_panel: true,
    hot_water_enabled: false,
    hot_water_temperature_entity: "",
    hot_water_production_entity: "",
  };
  const writes = [];
  panel._entries = [{ entry_id: "only-entry", title: "PumpSteer", version: "2.3.1-beta.1" }];
  panel._hass = {
    user: { is_admin: true },
    states: {
      "sensor.indoor": {
        entity_id: "sensor.indoor", state: "21.0",
        attributes: { device_class: "temperature", unit_of_measurement: "°C" },
      },
      "sensor.outdoor": {
        entity_id: "sensor.outdoor", state: "-2.0",
        attributes: { device_class: "temperature", unit_of_measurement: "°C" },
      },
      "sensor.non_price": {
        entity_id: "sensor.non_price", state: "3.2",
        attributes: { unit_of_measurement: "W" },
      },
      "sensor.fahrenheit": {
        entity_id: "sensor.fahrenheit", state: "70",
        attributes: { device_class: "temperature", unit_of_measurement: "°F" },
      },
      "sensor.price": {
        entity_id: "sensor.price", state: "1",
        attributes: { today: [1, 2, 3] },
      },
      "weather.home": {
        entity_id: "weather.home", state: "sunny", attributes: {},
      },
    },
    callWS: async (message) => {
      writes.push(message);
      if (message.type === "pumpsteer/config/get") return { values };
      return { success: true, values: message.values };
    },
  };
  await panel._loadSourceConfig();
  assert.equal(panel._sourceDraft.indoor_temp_entity, "sensor.indoor");
  assert.equal(panel._sourceCandidates("indoor_temp_entity").length, 2);
  assert.equal(panel._sourceCandidates("indoor_temp_entity_2").length, 3);
  assert.equal(panel._sourceCandidates("outdoor_temp_entity_2").length, 2);
  assert.match(panel._sourceRows(), /outdoor_temp_entity_2/);
  assert(!panel._sourceCandidates("electricity_price_entity").some(x => x.entity_id === "sensor.non_price"));
  assert.equal(panel._sourceCandidates("electricity_price_entity")[0].entity_id, "sensor.price");
  assert.match(panel._sourceRows(), /Indoor temperature|Inomhustemperatur/);
  assert.match(panel._sourceRows(), /Ohmigo/);
  assert.match(panel._sourceRows(), /GOS/);
  assert.match(panel._sourceStatus("indoor_temp_entity"), /valid|Giltig|Valid/);

  panel._onInput({
    type: "change",
    composedPath: () => [{ dataset: { source: "weather_entity" }, value: "" }],
  });
  assert.equal(panel._sourceDraft.weather_entity, "");
  await panel._saveSourceConfig();
  assert.equal(writes.at(-1).type, "pumpsteer/config/save");
  // The PumpSteer form sends only its own fields; WaterSteer saves separately.
  assert.equal(Object.keys(writes.at(-1).values).length, 22);
  assert(!Object.keys(writes.at(-1).values).some((key) => key.startsWith("hot_water_")));
  assert(!Object.keys(writes.at(-1).expected).some((key) => key.startsWith("hot_water_")));
  assert.equal(writes.at(-1).values.show_panel, true);
  assert.equal(writes.at(-1).expected.weather_entity, "weather.home");
  assert.equal(writes.at(-1).values.weather_entity, "");
  assert.equal(panel._sourceSnapshot.weather_entity, "");
  assert.equal(panel._sourceDraft.weather_entity, "");
  panel._hass.states["sensor.outdoor"].state = "unavailable";
  panel._hass.states["sensor.outdoor"].attributes = {};
  panel._hass.states["sensor.backup"] = {
    entity_id: "sensor.backup", state: "0", attributes: { unit_of_measurement: "°C" },
  };
  panel._onInput({
    type: "change",
    composedPath: () => [{ dataset: { source: "outdoor_temp_entity_2" }, value: "sensor.backup" }],
  });
  assert.match(panel._configInput("real_outdoor_entity"), /value="sensor.outdoor"/);
  await panel._saveSourceConfig();
  assert.equal(writes.at(-1).values.real_outdoor_entity, "sensor.outdoor");
  assert.equal(writes.at(-1).values.outdoor_temp_entity_2, "sensor.backup");
  panel._entries[0].entities = { control: "sensor.pumpsteer" };
  panel._hass.states["sensor.pumpsteer"] = {
    entity_id: "sensor.pumpsteer",
    state: "5",
    last_updated: "2026-12-14T06:00:00Z",
    attributes: { mode: "braking", status: "ok", indoor_temperature: 21, thermal_confidence: 0.7 },
  };
  panel._view = "debug";
  panel._lastSig = null;
  panel._renderDebug();
  assert.match(panel.shadowRoot.innerHTML, /thermal_confidence/);
  assert.match(panel.shadowRoot.innerHTML, /braking/);
  assert.match(panel.shadowRoot.innerHTML, /Diagnostik|Diagnostics/);

  // Debug exports must be useful for AI triage without leaking secrets or IDs.
  const attrs = panel._hass.states["sensor.pumpsteer"].attributes;
  attrs.status = "safe_mode: Missing sensors: sensor.private_bedroom";
  attrs.thermal_shadow = { "60": { status: "complete", completed: 2, skill: 0.6 } };
  attrs.price_plan = [{ start: "2026-12-14T07:00:00+01:00", price: 1.4, category: "expensive", token: "hidden" }];
  attrs.api_key = "api-super-secret";
  panel._hass.config = { version: "2026.12.0" };
  panel._hass.states["sensor.price"].attributes = {
    raw_today: [{ start: "2026-12-14T07:00:00+01:00", end: "2026-12-14T07:15:00+01:00", value: 1.2, secret: "hidden-raw" }],
    access_token: "do-not-export",
  };
  panel._hass.states["sensor.indoor"].attributes.friendly_name = "Bedroom private";
  const config = {
    ...values, indoor_temp_entity: "sensor.indoor",
    notify_service: "notify.mobile_app_private_person",
    modbus_service: "mqtt.publish",
    modbus_payload_template: "password: secret value",
  };
  const snapshot = panel._buildDebugSnapshot(config);
  const json = JSON.stringify(snapshot);
  assert.equal(snapshot.format, "pumpsteer-debug");
  assert.equal(snapshot.schema_version, 1);
  assert.equal(snapshot.home_assistant_version, "2026.12.0");
  assert.equal(snapshot.pumpsteer_version, "2.3.1-beta.1");
  assert.equal(snapshot.controller.attributes.mode, "braking");
  assert.equal(snapshot.controller.attributes.status, "safe_mode: Missing sensors: [entity]");
  assert.equal(snapshot.thermal_shadow["60"].skill, 0.6);
  assert.equal(snapshot.price_plan.included_slots[0].price, 1.4);
  assert.equal(snapshot.sources.electricity_price_entity.price_lists.raw_today.sampled_slots[0].price, 1.2);
  assert.equal(snapshot.sources.indoor_temp_entity.configured, true);
  assert.equal(snapshot.options.generic_output_enabled, true);
  for (const secret of [
    "api-super-secret", "hidden-raw", "do-not-export", "Bedroom private",
    "mobile_app_private_person", "password:", "sensor.indoor",
    "sensor.private_bedroom", "mqtt.publish", "sensor.price",
  ]) assert(!json.includes(secret), "Leaked " + secret);
  assert.match(json, /thermal_shadow/);
  assert.match(json, /raw_today/);
  assert.match(panel.shadowRoot.innerHTML, /download-debug/);

  // The download button must trigger a local JSON file (no outbound network).
  let downloaded = null;
  let clicked = false;
  let revoked = false;
  global.URL = {
    createObjectURL(blob) { downloaded = blob; return "blob:pumpsteer-test"; },
    revokeObjectURL(url) { assert.equal(url, "blob:pumpsteer-test"); revoked = true; },
  };
  global.document = {
    createElement(tag) {
      assert.equal(tag, "a");
      return { click() { clicked = true; }, remove() {} };
    },
    body: { appendChild() {} },
  };
  global.setTimeout = (fn) => { fn(); return 1; };
  await panel._onClick({ composedPath: () => [{ dataset: { action: "download-debug" } }] });
  assert(clicked);
  assert(downloaded instanceof Blob);
  assert(revoked);
  const downloadedJson = JSON.parse(await downloaded.text());
  assert.equal(downloadedJson.format, "pumpsteer-debug");
  assert.equal(downloadedJson.sources.electricity_price_entity.price_lists.raw_today.total_slots, 1);
  assert(!JSON.stringify(downloadedJson).includes("api-super-secret"));


  // A delayed config read must never mix diagnostics from two PumpSteer entries.
  let resolveDelayedConfig;
  panel._entries.push({
    entry_id: "another-entry", title: "PumpSteer B",
    entities: { control: "sensor.other_pumpsteer" },
  });
  panel._hass.states["sensor.other_pumpsteer"] = {
    entity_id: "sensor.other_pumpsteer", state: "-3",
    attributes: { mode: "safe_mode", indoor_temperature: 19 },
  };
  panel._hass.callWS = () => new Promise((resolve) => {
    resolveDelayedConfig = resolve;
  });
  panel._entryIndex = 0;
  downloaded = null;
  clicked = false;
  const delayedDownload = panel._downloadDebugData();
  assert.equal(typeof resolveDelayedConfig, "function");
  panel._entryIndex = 1;
  resolveDelayedConfig({ values: { ...values, indoor_temp_entity: "sensor.indoor" } });
  await delayedDownload;
  assert.equal(clicked, false, "A switched entry must not produce a download");
  assert.equal(downloaded, null, "A switched entry must not produce a Blob");

  console.log("Frontend full settings and debug smoke test passed");
})().catch((err) => { console.error(err); process.exitCode = 1; });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_panel_javascript_syntax_and_sensor_workflow():
    subprocess.run(["node", "--check", str(PANEL)], check=True)
    result = subprocess.run(
        ["node", "-e", NODE_SMOKE, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
