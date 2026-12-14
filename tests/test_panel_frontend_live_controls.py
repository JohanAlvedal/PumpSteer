"""Verify live switch feedback never guesses a physical Home Assistant state."""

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
  panel._entries = [{
    entry_id: "one-entry",
    title: "PumpSteer",
    entities: {
      notifications: "switch.ps_notify",
      ohmigo_push: "switch.ps_ohmigo",
      relay_guard: "switch.ps_relay_guard",
    },
  }];
  const states = {
    "switch.ps_notify": { state: "on" },
    "switch.ps_ohmigo": { state: "on" },
    "switch.ps_relay_guard": { state: "off" },
  };
  panel._hass = { user: { is_admin: true }, language: "sv", states };
  panel._view = "sources";
  let calls = [];
  let resolveService;
  panel._hass.callService = (...args) => {
    calls.push(args);
    return new Promise((resolve) => { resolveService = resolve; });
  };
  const timeouts = new Map();
  let nextTimer = 1;
  global.setTimeout = (fn) => {
    const id = nextTimer++;
    timeouts.set(id, fn);
    return id;
  };
  global.clearTimeout = (id) => timeouts.delete(id);

  // The actual state remains On until Home Assistant confirms Off.
  assert.match(panel._liveControls(), /aria-checked="true"/);
  assert.match(panel._liveControls(), /live-toggle on/);
  const started = panel._onClick({
    composedPath: () => [{ dataset: { action: "live-switch", key: "notifications" } }],
  });
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], ["switch", "turn_off", { entity_id: "switch.ps_notify" }]);
  assert.equal(panel._liveControlPending.notifications.target, "off");
  assert.match(panel._liveControls(), /Ändrar…/);
  assert.match(panel._liveControls(), /aria-busy="true"/);
  assert.match(panel._liveControls(), /aria-checked="true"/);
  assert.match(panel._liveControls(), /disabled/);
  await panel._toggleLiveControl("notifications");
  assert.equal(calls.length, 1, "Double click must not send duplicate commands");

  resolveService();
  await started;
  assert.match(panel._liveControls(), /Väntar på bekräftelse/);
  assert.equal(states["switch.ps_notify"].state, "on");
  states["switch.ps_notify"].state = "off";
  panel._reconcileLiveControls();
  assert.equal(panel._liveControlPending.notifications, undefined);
  assert.match(panel._liveControls(), /aria-checked="false"/);
  assert.match(panel._liveControls(), /Ändringen är bekräftad/);
  assert.equal(timeouts.size, 0);

  // HA changes made elsewhere must immediately affect the rendered control.
  panel._sourceDraft = {};
  panel._sourceSnapshot = {};
  panel._sourceLoading = false;
  panel._sourceSaving = false;
  panel._lastSig = null;
  panel._renderSources();
  const priorSignature = panel._lastSig;
  states["switch.ps_notify"].state = "on";
  panel._reconcileLiveControls();
  panel._renderSources();
  assert.notEqual(panel._lastSig, priorSignature);
  assert.match(panel._liveControls(), /aria-checked="true"/);

  // The existing Relay Guard safety confirmation must not be bypassed.
  let confirmed = 0;
  global.window = { confirm() { confirmed++; return false; } };
  await panel._toggleLiveControl("relay_guard");
  assert.equal(confirmed, 1);
  assert.equal(calls.length, 1);
  assert.equal(panel._liveControlPending.relay_guard, undefined);

  // An unsuccessful service call must leave the true HA state unchanged.
  panel._hass.callService = async () => { throw Error("offline"); };
  const realLog = console.error;
  console.error = () => {};
  try {
    await panel._toggleLiveControl("ohmigo_push");
  } finally {
    console.error = realLog;
  }
  assert.equal(states["switch.ps_ohmigo"].state, "on");
  assert.equal(panel._liveControlPending.ohmigo_push, undefined);
  assert.equal(panel._liveControlErrors.ohmigo_push, "failed");
  assert.match(panel._liveControls(), /Kunde inte ändra läget/);

  // A command accepted by HA can still remain unconfirmed: show timeout.
  panel._hass.callService = async () => {};
  await panel._toggleLiveControl("ohmigo_push");
  assert.equal(panel._liveControlPending.ohmigo_push.phase, "waiting");
  const timer = [...timeouts.values()][0];
  assert.equal(typeof timer, "function");
  timer();
  assert.equal(panel._liveControlPending.ohmigo_push, undefined);
  assert.equal(panel._liveControlErrors.ohmigo_push, "timeout");
  assert.match(panel._liveControls(), /har inte bekräftats/);
  assert.match(panel._liveControls(), /aria-checked="true"/);

  // No admin, unavailable entity or invalid keys must issue commands.
  panel._hass.user.is_admin = false;
  await panel._toggleLiveControl("notifications");
  assert.equal(calls.length, 1);
  panel._hass.user.is_admin = true;
  states["switch.ps_notify"].state = "unavailable";
  await panel._toggleLiveControl("notifications");
  await panel._toggleLiveControl("unknown");
  assert.equal(calls.length, 1);

  console.log("Live control feedback smoke tests passed");
})().catch((err) => { console.error(err); process.exitCode = 1; });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_panel_live_controls_wait_for_confirmed_home_assistant_state():
    subprocess.run(["node", "--check", str(PANEL)], check=True)
    result = subprocess.run(
        ["node", "-e", NODE_SMOKE, str(PANEL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
