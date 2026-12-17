"""Check the WaterSteer control mode selector and warning in the panel."""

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
global.HTMLElement = class {
  attachShadow() {
    let html = "";
    this.shadowRoot = {
      get innerHTML() { return html; },
      set innerHTML(v) { html = v; },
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

const MODES = JSON.parse(process.argv[2]);
const panel = new (components.get("pumpsteer-panel"))();
panel._entries = [{ entry_id: "a", title: "A", hot_water_enabled: true, entities: {} }];
panel._scheduleRender = () => {};
panel._hass = { language: process.argv[3], user: { is_admin: true }, states: {} };
panel._sourceDraft = {
  hot_water_enabled: true, hot_water_temperature_entity: "sensor.tank",
  hot_water_production_entity: "", hot_water_production_change_driven: false,
  hot_water_hygiene_entity: "", hot_water_control_mode: "block_only",
};
panel._sourceSnapshot = { ...panel._sourceDraft };
const html = () => { panel._lastSig = null; panel._renderHotWater(); return panel.shadowRoot.innerHTML; };

let page = html();
assert.match(page, /id="ps-source-hot_water_control_mode"/);
for (const mode of MODES) assert.match(page, new RegExp(`<option value="${mode}"`));
assert.match(page, /<option value="block_only" selected>/);
assert.doesNotMatch(page, /data-hw-mode-note/);

panel._onInput({ type: "change", composedPath: () => [{ dataset: { source: "hot_water_control_mode" }, value: "block_and_extra", type: "select-one" }] });
assert.equal(panel._sourceDraft.hot_water_control_mode, "block_and_extra");
page = html();
assert.match(page, /data-hw-mode-note/);
assert.match(page, /⚠/);
assert.match(page, process.argv[3] === "sv" ? /elpatronen/ : /immersion heater/);

panel._sourceDraft.hot_water_control_mode = "bogus";
assert.deepEqual(panel._sourceClientErrors().hot_water_control_mode, "invalid_control_mode");
for (const mode of MODES) {
  panel._sourceDraft.hot_water_control_mode = mode;
  assert.equal(panel._sourceClientErrors().hot_water_control_mode, undefined);
}
console.log("ok");
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("language", ["sv", "en"])
def test_control_mode_selector_and_warning(language):
    import json

    from custom_components.pumpsteer.hot_water.const import CONTROL_MODES

    result = subprocess.run(
        [
            "node",
            "-e",
            NODE_CHECK,
            str(PANEL),
            json.dumps(list(CONTROL_MODES)),
            language,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
