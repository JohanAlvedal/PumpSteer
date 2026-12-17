"""Check the per-browser theme preference without a browser dependency."""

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
const store = new Map();
global.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
let fullWrites = 0;
global.HTMLElement = class {
  constructor() { this.attrs = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  attachShadow() {
    let html = "";
    this.shadowRoot = {
      get innerHTML() { return html; }, set innerHTML(v) { html = v; fullWrites += 1; },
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
const Panel = components.get("pumpsteer-panel");
const click = (panel, action, value) => panel._onClick({ composedPath: () => [{ dataset: { action, value } }] });

(async () => {
  // Default: Auto follows Home Assistant, with no palette override.
  const panel = new Panel();
  panel._entries = [];
  panel._scheduleRender = () => {};
  panel._hass = { language: "sv", user: { is_admin: true }, states: {}, themes: { darkMode: true } };
  panel._applyTheme();
  assert.equal(panel._themePref, "auto");
  assert.equal(panel.attrs["data-theme"], "dark");
  assert.equal(panel.attrs["data-theme-override"], undefined);
  assert.match(panel._header(null), /aria-label="Tema: Auto"/);

  // Forcing Light inside a dark Home Assistant swaps the panel palette only.
  panel._sourceDraft = { indoor_temp_weight_1: "2,5" };
  await click(panel, "theme-menu");
  assert.equal(panel._themeMenuOpen, true);
  assert.match(panel._themeControl(), /role="menu"/);
  assert.match(panel._themeControl(), /Auto – följer Home Assistant.*Ljust.*Mörkt/s);
  const writes = fullWrites;
  await click(panel, "theme-set", "light");
  assert.equal(panel.attrs["data-theme"], "light");
  assert.equal(panel.attrs["data-theme-override"], "light");
  assert.equal(store.get("pumpsteer.theme"), "light");
  assert.equal(panel._themeMenuOpen, false);
  assert.equal(fullWrites, writes, "a theme change never rebuilds the page");
  assert.equal(panel._sourceDraft.indoor_temp_weight_1, "2,5", "unsaved edits are kept");

  // Light in a light Home Assistant needs no override; the user's theme stays.
  panel._hass = { ...panel._hass, themes: { darkMode: false } };
  panel._applyTheme();
  assert.equal(panel.attrs["data-theme"], "light");
  assert.equal(panel.attrs["data-theme-override"], undefined);

  // The choice is remembered by the next panel instance (next visit).
  const next = new Panel();
  assert.equal(next._themePref, "light");
  next._hass = { language: "en", themes: { darkMode: true } };
  next._applyTheme();
  assert.equal(next.attrs["data-theme-override"], "light");
  assert.match(next._header(null), /aria-label="Theme: Light"/);

  // Dark, then back to Auto; invalid stored values fall back to Auto.
  next._setThemePref("dark");
  assert.equal(next.attrs["data-theme"], "dark");
  assert.equal(next.attrs["data-theme-override"], undefined);
  next._setThemePref("auto");
  assert.equal(store.get("pumpsteer.theme"), "auto");
  store.set("pumpsteer.theme", "purple");
  assert.equal(new Panel()._themePref, "auto");
})().catch((err) => { console.error(err); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_theme_preference_is_local_and_immediate():
    result = subprocess.run(
        ["node", "-e", NODE_CHECK, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
