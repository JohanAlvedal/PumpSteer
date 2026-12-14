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
    real_outdoor_entity: "sensor.outdoor",
    electricity_price_entity: "sensor.price",
    price_tomorrow_entity: "sensor.price",
    weather_entity: "weather.home",
  };
  const writes = [];
  panel._entries = [{ entry_id: "only-entry", title: "PumpSteer" }];
  panel._hass = {
    user: { is_admin: true },
    states: {
      "sensor.indoor": {
        entity_id: "sensor.indoor", state: "21.0",
        attributes: { device_class: "temperature", unit_of_measurement: "°C" },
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
      if (message.type === "pumpsteer/sensor_config/get") return { values };
      return { success: true, values: message.values };
    },
  };
  await panel._loadSourceConfig();
  assert.equal(panel._sourceDraft.indoor_temp_entity, "sensor.indoor");
  assert.equal(panel._sourceCandidates("indoor_temp_entity").length, 1);
  assert.equal(panel._sourceCandidates("electricity_price_entity")[0].state.entity_id, "sensor.price");
  assert.match(panel._sourceRows(), /Sensorer|Indoor temperature|Inomhustemperatur/);

  panel._onInput({
    type: "change",
    composedPath: () => [{ dataset: { source: "weather_entity" }, value: "" }],
  });
  assert.equal(panel._sourceDraft.weather_entity, "");
  await panel._saveSourceConfig();
  assert.equal(writes.at(-1).type, "pumpsteer/sensor_config/save");
  assert.equal(writes.at(-1).expected.weather_entity, "weather.home");
  assert.equal(writes.at(-1).values.weather_entity, "");
  assert.equal(panel._sourceSnapshot.weather_entity, "");
  assert.equal(panel._sourceDraft.weather_entity, "");
  console.log("Frontend sensor config smoke test passed");
})().catch((err) => { console.error(err); process.exitCode = 1; });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_panel_javascript_syntax_and_sensor_workflow():
    subprocess.run(["node", "--check", str(PANEL)], check=True)
    subprocess.run(
        ["node", "-e", NODE_SMOKE, str(PANEL)],
        check=True,
        capture_output=True,
        text=True,
    )

def test_formatter_diagnostic():
    """Temporary diagnostic: report exact Ruff formatting diff in CI."""
    if shutil.which("ruff") is None:
        pytest.skip("Ruff not available")
    result = subprocess.run(
        [
            "ruff",
            "format",
            "--diff",
            "custom_components/pumpsteer/panel.py",
            "custom_components/pumpsteer/sensor_config.py",
            "tests/test_panel_sensor_config.py",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
