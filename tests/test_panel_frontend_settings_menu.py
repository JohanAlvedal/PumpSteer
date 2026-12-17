"""Check the main menu and the Settings sub-tabs without a browser dependency."""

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
panel._entries = [{ entry_id: "one", title: "PumpSteer", hot_water_enabled: true, entities: {} }];
panel._scheduleRender = () => {};
let loads = 0;
panel._loadSourceConfig = () => { loads += 1; };

const mainTabs = () => {
  const main = panel._navigation().split("</nav>")[0];
  return [...main.matchAll(/data-value="([^"]+)"/g)].map((m) => m[1]);
};
const subTabs = () => {
  const parts = panel._navigation().split("</nav>");
  return parts.length > 2 ? [...parts[1].matchAll(/data-value="([^"]+)"/g)].map((m) => m[1]) : [];
};
const click = (value) => panel._onClick({
  composedPath: () => [{ dataset: { action: "view", value } }],
});

(async () => {
  // Admin: PumpSteer | WaterSteer | Settings, with Settings right-most.
  panel._hass = { language: "en", user: { is_admin: true }, states: {} };
  panel._view = "overview";
  assert.deepEqual(mainTabs(), ["overview", "hot_water", "settings"]);
  assert.match(panel._navigation(), />PumpSteer<.*>WaterSteer<.*>Settings</s);
  assert.deepEqual(subTabs(), []);

  await click("settings");
  assert.equal(panel._view, "sources");
  assert.equal(loads, 1);
  assert.deepEqual(subTabs(), ["sources", "hot_water_settings", "debug"]);
  assert.match(panel._navigation(), /Sensors &amp; Connections<.*>WaterSteer<.*>Debug</s);
  assert.match(panel._navigation(), /data-value="settings" aria-current="page"/);

  await click("hot_water_settings");
  assert.equal(panel._view, "hot_water_settings");
  assert.match(panel._navigation(), /data-value="hot_water_settings" aria-current="page"/);
  assert.match(panel._navigation(), /data-value="settings" aria-current="page"/);
  await click("settings");
  assert.equal(panel._view, "hot_water_settings");

  await click("debug");
  assert.equal(panel._view, "debug");
  assert.match(panel._navigation(), /data-value="debug" aria-current="page"/);
  // Clicking Settings again keeps the current sub-tab.
  await click("settings");
  assert.equal(panel._view, "debug");
  await click("hot_water");
  assert.equal(panel._view, "hot_water");
  assert.deepEqual(subTabs(), []);

  // Non-admin: Settings opens Debug only; Sensors stays admin-only.
  panel._hass = { language: "sv", user: { is_admin: false }, states: {} };
  panel._view = "overview";
  assert.deepEqual(mainTabs(), ["overview", "hot_water", "settings"]);
  assert.match(panel._navigation(), />Inställningar</);
  await click("settings");
  assert.equal(panel._view, "debug");
  assert.deepEqual(subTabs(), ["debug"]);
  await click("sources");
  assert.equal(panel._view, "debug");
  // WaterSteer settings are admin-only too.
  await click("hot_water_settings");
  assert.equal(panel._view, "debug");
  panel._view = "hot_water_settings";
  panel._render();
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /ps-source-hot_water_enabled/);

  // WaterSteer stays hidden for non-admins while it is disabled.
  panel._entries[0].hot_water_enabled = false;
  panel._view = "overview";
  assert.deepEqual(mainTabs(), ["overview", "settings"]);
})().catch((err) => { console.error(err); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_main_menu_and_settings_sub_tabs():
    result = subprocess.run(
        ["node", "-e", NODE_CHECK, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
