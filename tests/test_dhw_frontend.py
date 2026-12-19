"""Check the optional hot water panel without a browser dependency."""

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
    this.shadowRoot = { innerHTML: "", addEventListener() {}, querySelector() { return null; } };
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

const panel = new (components.get("pumpsteer-panel"))();
panel._entries = [{
  entry_id: "one",
  title: "PumpSteer",
  hot_water_enabled: false,
  entities: {
    dhw_block_requested: "binary_sensor.pumpsteer_dhw_block_requested",
    dhw_extra_requested: "binary_sensor.pumpsteer_dhw_extra_requested",
    dhw_safety: "binary_sensor.pumpsteer_dhw_safety",
    dhw_temperature: "sensor.pumpsteer_dhw_temperature",
    dhw_status: "sensor.pumpsteer_dhw_status",
    dhw_remaining: "sensor.pumpsteer_dhw_remaining",
    dhw_confidence: "sensor.pumpsteer_dhw_confidence",
  },
}];
panel._hass = { language: "sv", user: { is_admin: true }, states: {
  "sensor.tank": { entity_id: "sensor.tank", state: "52", attributes: { unit_of_measurement: "°C" } },
  "binary_sensor.hygiene": { entity_id: "binary_sensor.hygiene", state: "off", attributes: {} },
  "sensor.bad_production": { entity_id: "sensor.bad_production", state: "50", attributes: { unit_of_measurement: "°F" } },
  "sensor.good_production": { entity_id: "sensor.good_production", state: "100", attributes: { unit_of_measurement: "W" } },
}};
panel._sourceDraft = { hot_water_enabled: false, hot_water_temperature_entity: "", hot_water_production_entity: "", hot_water_hygiene_entity: "" };
panel._sourceSnapshot = { ...panel._sourceDraft };
assert.match(panel._navigation(), /WaterSteer/);
panel._renderHotWater();
// The WaterSteer tab has no settings form; admins get a link to Settings.
assert.doesNotMatch(panel.shadowRoot.innerHTML, /Aktivera WaterSteer/);
assert.match(panel.shadowRoot.innerHTML, /WaterSteer är avstängt/);
assert.match(panel.shadowRoot.innerHTML, /data-value="hot_water_settings"/);
// Static safety information is shown on the tab, also while WaterSteer is off.
assert.match(panel.shadowRoot.innerHTML, /data-hw-safety/);
assert.match(panel.shadowRoot.innerHTML, /Säkerhet och ansvar/);
assert.match(panel.shadowRoot.innerHTML, /eget ansvar/);
assert.match(panel.shadowRoot.innerHTML, /Ghost Mode/);
panel._view = "hot_water_settings";
panel._lastSig = null;
panel._renderHotWaterSettings();
assert.match(panel.shadowRoot.innerHTML, /Aktivera WaterSteer/);
// The same notice precedes the settings form; it adds no input or button.
assert.match(panel.shadowRoot.innerHTML, /data-hw-safety/);
assert.ok(panel.shadowRoot.innerHTML.indexOf("data-hw-safety") < panel.shadowRoot.innerHTML.indexOf("Aktivera WaterSteer"));
assert.doesNotMatch(panel.shadowRoot.innerHTML.match(/<section class="card safety-note"[\s\S]*?<\/section>/)[0], /<input|<button|<select/);
assert.match(panel.shadowRoot.innerHTML, /data-scope="hot_water"/);
assert.doesNotMatch(panel.shadowRoot.innerHTML, /ps-source-hot_water_temperature_entity/);
assert.equal(panel._sourceCandidates("hot_water_temperature_entity")[0].entity_id, "sensor.tank");
assert.equal(panel._sourceCandidates("hot_water_hygiene_entity")[0].entity_id, "binary_sensor.hygiene");
assert.deepEqual(panel._sourceCandidates("hot_water_production_entity").map((state) => state.entity_id), ["binary_sensor.hygiene", "sensor.good_production"]);
assert.equal(panel._sourceDraft.hot_water_temperature_entity, "");
assert.equal(panel._sourceDraft.hot_water_hygiene_entity, "");

panel._sourceDraft.hot_water_enabled = true;
panel._hass.states["binary_sensor.pumpsteer_dhw_block_requested"] = { state: "on" };
panel._hass.states["binary_sensor.pumpsteer_dhw_extra_requested"] = { state: "off" };
panel._hass.states["binary_sensor.pumpsteer_dhw_safety"] = { state: "off", attributes: { warnings: [] } };
panel._hass.states["sensor.pumpsteer_dhw_temperature"] = { state: "52" };
panel._hass.states["sensor.pumpsteer_dhw_status"] = {
  state: "holding",
  attributes: { reason: "safe_to_hold_for_price_plan", next_charge: "2026-12-14T20:00:00+01:00", price_plan_status: "price_hold", learning_status: "ready" },
};
panel._hass.states["sensor.pumpsteer_dhw_remaining"] = { state: "360" };
panel._hass.states["sensor.pumpsteer_dhw_confidence"] = { state: "70" };
panel._renderHotWaterSettings();
assert.match(panel.shadowRoot.innerHTML, /ps-source-hot_water_temperature_entity/);
assert.match(panel.shadowRoot.innerHTML, /ps-source-hot_water_hygiene_entity/);
// Status follows the saved configuration, not the unsaved checkbox.
panel._view = "hot_water";
panel._renderHotWater();
assert.doesNotMatch(panel.shadowRoot.innerHTML, /Blockering begärs/);
panel._entries[0].hot_water_enabled = true;
panel._loadHotWaterPlan = () => {};
panel._loadHotWaterHistory = () => {};
panel._renderHotWater();
assert.match(panel.shadowRoot.innerHTML, /Blockering begärs/);
assert.match(panel.shadowRoot.innerHTML, /endast en begäran/);
assert.match(panel.shadowRoot.innerHTML, /Temperaturen och prognosen/);
assert.doesNotMatch(panel.shadowRoot.innerHTML, /ps-source-hot_water_temperature_entity/);
assert.match(panel.shadowRoot.innerHTML, /id="hw-open-settings"/);

panel._hass.states["sensor.pumpsteer_dhw_status"].attributes = {reason: "waiting_for_planned_precharge_window", explanation: "Waiting for the planned precharge window."};
panel._renderHotWater();
assert.match(panel.shadowRoot.innerHTML, /Waiting for the planned precharge window/);
panel._hass.user.is_admin = false;
panel._renderHotWater();
assert.doesNotMatch(panel.shadowRoot.innerHTML, /Aktivera WaterSteer/);
assert.doesNotMatch(panel.shadowRoot.innerHTML, /hw-open-settings/);
panel._entries[0].hot_water_enabled = false;
assert.doesNotMatch(panel._navigation(), /WaterSteer/);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_hot_water_tab_and_sensor_selection():
    result = subprocess.run(
        ["node", "-e", NODE_SMOKE, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_watersteer_safety_notice_in_both_languages():
    """The safety notice exists in Swedish and English with the same points."""
    source = PANEL.read_text(encoding="utf-8")
    assert source.count("safetyPoints: [") == 2
    for text in (
        "Säkerhet och ansvar",
        "eget ansvar",
        "inget självständigt säkerhetssystem",
        "Safety and responsibility",
        "own risk",
        "not an independent safety system",
        "Ghost Mode",
    ):
        assert text in source
