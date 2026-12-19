import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const panelUrl = new URL(
  "../custom_components/pumpsteer/frontend/pumpsteer-panel.js",
  import.meta.url,
);
const source = fs.readFileSync(panelUrl, "utf8");

class FakeShadowRoot {
  constructor() {
    this.innerHTML = "";
    this.listeners = new Map();
  }
  addEventListener(type, fn) {
    this.listeners.set(type, fn);
  }
  querySelector() {
    return null;
  }
}

class FakeHTMLElement {
  constructor() {
    this.shadowRoot = null;
  }
  attachShadow() {
    this.shadowRoot = new FakeShadowRoot();
    return this.shadowRoot;
  }
  addEventListener() {}
}

const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.window = {
  addEventListener() {},
  removeEventListener() {},
};
globalThis.customElements = {
  define(name, ctor) {
    registry.set(name, ctor);
  },
  get(name) {
    return registry.get(name);
  },
};
globalThis.requestAnimationFrame = (cb) => setTimeout(cb, 0);

vm.runInThisContext(source, { filename: panelUrl.pathname });

const PanelClass = registry.get("pumpsteer-panel");
assert.ok(PanelClass, "pumpsteer-panel must register via customElements.define");

function makeHass({
  language = "en",
  multiSensors,
  indoorTemp = 21.0,
  updated = "2026-12-04T12:00:00Z",
}) {
  const states = {
    "sensor.pumpsteer_main": {
      state: "-5.0",
      last_updated: updated,
      attributes: {
        mode: "normal",
        outdoor_temperature: -3.0,
        indoor_temperature: indoorTemp,
        target_temperature: 21.0,
        current_price: 1.25,
        current_price_unit: "SEK/kWh",
        price_category: "normal",
        p30: 0.9,
        p80: 1.8,
        last_updated: updated,
        status: "Running",
        thermal_confidence_percent: 80,
      },
    },
    "sensor.pumpsteer_main_indoor": {
      state: String(indoorTemp),
      last_updated: updated,
      attributes: {
        sensors: multiSensors,
      },
    },
    "sensor.living_room": {
      state: "21.0",
      attributes: { friendly_name: "Living room" },
    },
    "sensor.hallway": {
      state: "21.0",
      attributes: { friendly_name: "Hallway" },
    },
    "sensor.bedroom": {
      state: "21.0",
      attributes: { friendly_name: "Bedroom" },
    },
    "sensor.pumpsteer_single": {
      state: "-4.0",
      last_updated: updated,
      attributes: {
        mode: "normal",
        outdoor_temperature: -3.0,
        indoor_temperature: 20.5,
        target_temperature: 21.0,
        current_price: 1.1,
        current_price_unit: "SEK/kWh",
        price_category: "normal",
        p30: 0.9,
        p80: 1.8,
        last_updated: updated,
        status: "Running",
        thermal_confidence_percent: 50,
      },
    },
    "sensor.pumpsteer_single_indoor": {
      state: "20.5",
      last_updated: updated,
      attributes: {
        sensors: [
          {
            entity_id: "sensor.living_room",
            configured_weight: 1.0,
            effective_weight: 1.0,
            active: true,
          },
        ],
      },
    },
  };

  return {
    language,
    locale: { language, time_format: "24" },
    states,
    async callWS(msg) {
      if (msg.type === "pumpsteer/entities") {
        return [
          {
            title: "Main House",
            entities: {
              control: "sensor.pumpsteer_main",
              controller_status: "sensor.pumpsteer_main_status",
              indoor: "sensor.pumpsteer_main_indoor",
            },
          },
          {
            title: "Guest House",
            entities: {
              control: "sensor.pumpsteer_single",
              indoor: "sensor.pumpsteer_single_indoor",
            },
          },
        ];
      }
      return {};
    },
    async callApi() {
      return [];
    },
  };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 20));
const panel = new PanelClass();

// 1. Normal multi-sensor operation (English)
panel.hass = makeHass({
  language: "en",
  multiSensors: [
    { entity_id: "sensor.living_room", configured_weight: 6, effective_weight: 0.6, active: true },
    { entity_id: "sensor.hallway", configured_weight: 3, effective_weight: 0.3, active: true },
    { entity_id: "sensor.bedroom", configured_weight: 1, effective_weight: 0.1, active: true },
  ],
});
await flush();

let html = panel.shadowRoot.innerHTML;
assert.match(html, />Weighted indoor</);
assert.match(html, /class="indoor-mix"/);
assert.equal((html.match(/class="mix-row"/g) || []).length, 3);
assert.match(html, /Living room<\/span><span>60%<\/span>/);
assert.match(html, /Hallway<\/span><span>30%<\/span>/);
assert.match(html, /Bedroom<\/span><span>10%<\/span>/);
assert.match(html, /width:60%/);
assert.match(html, /width:30%/);
assert.match(html, /width:10%/);

// 2. Sensor dropout while weighted temperature stays identical (21.0 C)
panel.hass = makeHass({
  language: "en",
  indoorTemp: 21.0,
  updated: "2026-12-04T12:00:00Z",
  multiSensors: [
    { entity_id: "sensor.living_room", configured_weight: 6, effective_weight: 0.8571, active: true },
    { entity_id: "sensor.hallway", configured_weight: 3, effective_weight: 0.0, active: false },
    { entity_id: "sensor.bedroom", configured_weight: 1, effective_weight: 0.1429, active: true },
  ],
});
await flush();

html = panel.shadowRoot.innerHTML;
assert.match(html, /class="mix-row off"/);
assert.match(html, /Hallway<\/span><span>unavailable<\/span>/);
assert.match(html, /Living room<\/span><span>86%<\/span>/);
assert.match(html, /Bedroom<\/span><span>14%<\/span>/);
assert.match(html, /width:86%/);
assert.match(html, /width:0%/);
assert.match(html, /width:14%/);

// 3. Sensor recovery
panel.hass = makeHass({
  language: "en",
  indoorTemp: 21.0,
  updated: "2026-12-04T12:01:00Z",
  multiSensors: [
    { entity_id: "sensor.living_room", configured_weight: 6, effective_weight: 0.6, active: true },
    { entity_id: "sensor.hallway", configured_weight: 3, effective_weight: 0.3, active: true },
    { entity_id: "sensor.bedroom", configured_weight: 1, effective_weight: 0.1, active: true },
  ],
});
await flush();

html = panel.shadowRoot.innerHTML;
assert.equal(html.includes("mix-row off"), false);
assert.match(html, /Hallway<\/span><span>30%<\/span>/);

// 4. Switch to single-sensor installation: preserves plain Indoor presentation
await panel._onClick({
  composedPath: () => [{ dataset: { action: "entry", value: "1" } }],
});
await flush();

html = panel.shadowRoot.innerHTML;
assert.match(html, />Indoor</);
assert.equal(html.includes("Weighted indoor"), false);
assert.equal(html.includes('class="indoor-mix"'), false);
assert.equal(html.includes('class="mix-row'), false);

// 5. Switch back to multi-sensor installation
await panel._onClick({
  composedPath: () => [{ dataset: { action: "entry", value: "0" } }],
});
await flush();

html = panel.shadowRoot.innerHTML;
assert.match(html, />Weighted indoor</);
assert.equal((html.match(/class="mix-row"/g) || []).length, 3);

// 6. Swedish localization
panel.hass = makeHass({
  language: "sv",
  multiSensors: [
    { entity_id: "sensor.living_room", configured_weight: 6, effective_weight: 0.75, active: true },
    { entity_id: "sensor.hallway", configured_weight: 3, effective_weight: 0.0, active: false },
    { entity_id: "sensor.bedroom", configured_weight: 1, effective_weight: 0.25, active: true },
  ],
});
await flush();

html = panel.shadowRoot.innerHTML;
assert.match(html, />Viktad inomhus</);
assert.match(html, /Hallway<\/span><span>bortfallen<\/span>/);


// 7. A missing numeric output cannot hide an independently published Safe Mode.
const safeHass = makeHass({ language: "en", multiSensors: [] });
safeHass.states["sensor.pumpsteer_main"] = { state: "unavailable", attributes: {}, last_updated: "2026-12-04T12:02:00Z" };
safeHass.states["sensor.pumpsteer_main_status"] = {
  state: "safe_mode",
  attributes: { status: "safe_mode (no data): Missing sensors", receiver_state: "unverified" },
  last_updated: "2026-12-04T12:02:00Z",
};
panel.hass = safeHass;
await flush();
html = panel.shadowRoot.innerHTML;
assert.match(html, /Safe mode/);
assert.match(html, /Missing sensors/);
assert.equal(panel._controlAttributes(safeHass.states["sensor.pumpsteer_main"]).mode, "safe_mode");
assert.equal(panel._buildDebugSnapshot().entities.controller_status.state, "safe_mode");
