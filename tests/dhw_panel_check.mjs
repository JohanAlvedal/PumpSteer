// Browser-free checks for the hot water tab: form stability and charts.
// Usage: node tests/dhw_panel_check.mjs <scenario>
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const panelUrl = new URL("../custom_components/pumpsteer/frontend/pumpsteer-panel.js", import.meta.url);

// Minimal shadow DOM: a full innerHTML write replaces every element and drops
// focus, exactly like a real browser. Containers can be queried by id or
// attribute so partial updates can be observed.
class FakeElement {
  constructor(root, key) {
    this.root = root;
    this.key = key;
    this._html = "";
    this.dataset = {};
    this.style = {};
    this.hidden = true;
    this.selectionStart = null;
    this.selectionEnd = null;
  }
  get innerHTML() { return this._html; }
  set innerHTML(value) {
    this._html = value;
    this.root.partialWrites.push(this.key);
  }
  focus() { this.root.activeElement = this; }
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  getBoundingClientRect() { return { left: 0, width: 1040, top: 0, height: 300 }; }
  querySelector(selector) { return this.root.querySelector(`${this.key} ${selector}`); }
  remove() {}
  addEventListener() {}
}

class FakeShadowRoot {
  constructor() {
    this._html = "";
    this.fullWrites = 0;
    this.partialWrites = [];
    this.generation = 0;
    this.elements = new Map();
    this.activeElement = null;
  }
  get innerHTML() { return this._html; }
  set innerHTML(value) {
    this._html = value;
    this.fullWrites += 1;
    this.generation += 1;
    this.elements = new Map();
    this.activeElement = null; // A rebuilt DOM loses focus and closes dropdowns.
  }
  addEventListener() {}
  querySelector(selector) {
    const last = selector.trim().split(/\s+/).pop();
    let token = null;
    let m;
    if ((m = last.match(/^#([\w-]+)$/))) token = `id="${m[1]}"`;
    else if ((m = last.match(/^\[([\w-]+)="([^"]*)"\]$/))) token = `${m[1]}="${m[2]}"`;
    else if ((m = last.match(/^\.([\w-]+)$/))) token = new RegExp(`class="[^"]*\\b${m[1]}\\b`);
    if (!token) return null;
    const html = this._html + Object.values(Object.fromEntries(this.elements)).map((e) => e._html).join("");
    const found = typeof token === "string" ? html.includes(token) : token.test(html);
    if (!found) return null;
    if (!this.elements.has(last)) {
      const element = new FakeElement(this, last);
      if (last.startsWith("#")) element.id = last.slice(1);
      this.elements.set(last, element);
    }
    return this.elements.get(last);
  }
  querySelectorAll() { return []; }
}

class FakeHTMLElement {
  attachShadow() {
    this.shadowRoot = new FakeShadowRoot();
    return this.shadowRoot;
  }
  addEventListener() {}
}

const registry = new Map();
globalThis.HTMLElement = FakeHTMLElement;
globalThis.window = { addEventListener() {}, removeEventListener() {}, confirm: () => true };
globalThis.customElements = { define: (n, c) => registry.set(n, c), get: (n) => registry.get(n) };
globalThis.requestAnimationFrame = () => 1; // Renders are driven explicitly below.
vm.runInThisContext(fs.readFileSync(panelUrl, "utf8"), { filename: panelUrl.pathname });
const Panel = registry.get("pumpsteer-panel");

const ENTITIES = {
  control: "sensor.pumpsteer",
  dhw_block_requested: "binary_sensor.pumpsteer_dhw_block_requested",
  dhw_extra_requested: "binary_sensor.pumpsteer_dhw_extra_requested",
  dhw_safety: "binary_sensor.pumpsteer_dhw_safety",
  dhw_temperature: "sensor.pumpsteer_dhw_temperature",
  dhw_status: "sensor.pumpsteer_dhw_status",
  dhw_remaining: "sensor.pumpsteer_dhw_remaining",
  dhw_confidence: "sensor.pumpsteer_dhw_confidence",
};

function baseStates(tank = 52.0, status = "learning", tick = 0) {
  const updated = new Date(Date.UTC(2026, 11, 15, 12, 0, tick)).toISOString();
  return {
    "sensor.tank": { entity_id: "sensor.tank", state: String(tank), last_updated: updated, attributes: { unit_of_measurement: "°C", friendly_name: "Tank top" } },
    "sensor.tank2": { entity_id: "sensor.tank2", state: "49", last_updated: updated, attributes: { unit_of_measurement: "°C", friendly_name: "Tank middle" } },
    "sensor.dhw_power": { entity_id: "sensor.dhw_power", state: "0", last_updated: updated, attributes: { unit_of_measurement: "W" } },
    "binary_sensor.hygiene": { entity_id: "binary_sensor.hygiene", state: "off", last_updated: updated, attributes: {} },
    "sensor.price": { entity_id: "sensor.price", state: "1.2", last_updated: updated, attributes: { unit_of_measurement: "SEK/kWh" } },
    [ENTITIES.dhw_block_requested]: { state: tick % 2 ? "on" : "off", last_updated: updated, attributes: { decision_timestamp: updated } },
    [ENTITIES.dhw_extra_requested]: { state: "off", last_updated: updated, attributes: {} },
    [ENTITIES.dhw_safety]: { state: "off", last_updated: updated, attributes: { warnings: [] } },
    [ENTITIES.dhw_temperature]: { state: String(tank), last_updated: updated, attributes: {} },
    [ENTITIES.dhw_status]: { state: status, last_updated: updated, attributes: { reason: "insufficient_confidence", learning_status: "learning", price_plan_status: "learning", hygiene_status: "inactive" } },
    [ENTITIES.dhw_remaining]: { state: "300", last_updated: updated, attributes: {} },
    [ENTITIES.dhw_confidence]: { state: String(tick), last_updated: updated, attributes: {} },
  };
}

const CONFIG = {
  hot_water_enabled: true,
  hot_water_temperature_entity: "sensor.tank",
  hot_water_production_entity: "sensor.dhw_power",
  hot_water_hygiene_entity: "",
  electricity_price_entity: "sensor.price",
};

function makePanel({ admin = true, enabled = true, ws = {}, language = "sv" } = {}) {
  const panel = new Panel();
  const calls = [];
  panel._entries = [{ entry_id: "one", title: "PumpSteer", hot_water_enabled: enabled, entities: ENTITIES }];
  panel._hass = {
    language,
    locale: { language, time_zone: "server", time_format: "24" },
    config: { time_zone: "Europe/Stockholm" },
    user: { is_admin: admin },
    states: baseStates(),
    callWS: async (msg) => {
      calls.push(msg);
      const handler = ws[msg.type];
      if (handler) return handler(msg);
      if (msg.type === "pumpsteer/hot_water/plan") return planPayload();
      if (msg.type === "history/history_during_period") return {};
      if (msg.type === "pumpsteer/config/get") return { values: { ...CONFIG, hot_water_enabled: enabled } };
      throw new Error(`unexpected ${msg.type}`);
    },
  };
  panel._calls = calls;
  panel._view = "hot_water";
  return panel;
}

async function settle() {
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setImmediate(resolve));
}

function update(panel, tick, { tank = 52 + tick / 10, status = "learning" } = {}) {
  // Home Assistant sends a fresh states object on every state change.
  panel._hass = { ...panel._hass, states: baseStates(tank, status, tick) };
  panel._render();
}


const HOUR = 3600000;
let NOW = Date.UTC(2026, 11, 15, 12, 0);
const realNow = Date.now;
Date.now = () => NOW;

function slots(start, count, minutes, price = (i) => 1 + (i % 6) / 2, skip = []) {
  const out = [];
  for (let i = 0; i < count; i += 1) {
    if (skip.includes(i)) continue;
    const s = start + i * minutes * 60000;
    out.push({ start: new Date(s).toISOString(), end: new Date(s + minutes * 60000).toISOString(), price: price(i) });
  }
  return out;
}

function planPayload({ ready = false, prices = slots(NOW, 24, 60), block = false, sources = {}, available = true } = {}) {
  const steps = [];
  for (let i = 0; i < 48; i += 1) {
    const s = NOW + i * 15 * 60000;
    steps.push({ start: new Date(s).toISOString(), end: new Date(s + 15 * 60000).toISOString(), temperature: 52 - i * 0.05 + (i >= 12 && i < 16 ? (i - 11) * 2 : 0), heating: i >= 12 && i < 16 });
  }
  return {
    entry_id: "one", enabled: true, available, stale: false,
    production_threshold_w: 50,
    sources: { temperature: "sensor.tank", production: "sensor.dhw_power", hygiene: null, price: "sensor.price", ...sources },
    thresholds: { absolute_minimum: 41, comfort_minimum: 46, normal_target: 51, precharge_target: 56 },
    min_confidence: 50, confidence: ready ? 72 : 0, learning_status: ready ? "ready" : "learning",
    temperature: 52, prices, price_unit: "SEK/kWh", price_reason: "valid",
    plan: ready
      ? { status: "price_hold", next_charge: new Date(NOW + 3 * HOUR).toISOString(), charge_end: new Date(NOW + 4 * HOUR).toISOString() }
      : { status: "learning", next_charge: null, charge_end: null },
    forecast: ready ? { optimized: steps, normal: steps.map((x) => ({ ...x, temperature: x.temperature - 0.5 })) } : null,
    forecast_reason: ready ? null : "insufficient_confidence",
    advisory: { block, extra_hot_water: false, intent: block ? "hold" : "normal", hold_until: block ? new Date(NOW + 3 * HOUR).toISOString() : null },
  };
}

async function chartPanel(payload, history = {}) {
  const ws = {
    "pumpsteer/hot_water/plan": () => payload,
    "history/history_during_period": (msg) => (typeof history === "function" ? history(msg) : history),
  };
  const panel = makePanel({ ws });
  await panel._loadSourceConfig();
  panel._render();
  await settle();
  panel._render();
  await settle();
  panel._render();
  return panel;
}

function liveHtml(panel, key) {
  // The fake DOM does not parse markup, so read what the panel last rendered
  // into the container, and check that the container is mounted.
  assert.ok(panel.shadowRoot.querySelector(`[data-hw-live="${key}"]`), `${key} container mounted`);
  const element = panel.shadowRoot.querySelector(`[data-hw-live="${key}"]`);
  return element.innerHTML || panel._hwLive[key];
}
const count = (html, re) => (html.match(re) || []).length;

const scenarios = {};

scenarios.form_stays_mounted = async () => {
  // Settings → WaterSteer holds the form; the WaterSteer tab only status and charts.
  const panel = makePanel();
  panel._view = "hot_water_settings";
  await panel._loadSourceConfig();
  await settle();
  panel._render();
  const root = panel.shadowRoot;
  const writes = root.fullWrites;
  assert.match(root.innerHTML, /id="ps-source-hot_water_temperature_entity"/);
  assert.doesNotMatch(root.innerHTML, /data-hw-live="status"/, "no live status in the settings form");

  // 1. The user opens the temperature dropdown.
  const select = root.querySelector("#ps-source-hot_water_temperature_entity");
  select.focus();
  const generation = root.generation;
  for (let tick = 1; tick <= 25; tick += 1) update(panel, tick);
  assert.equal(root.fullWrites, writes, "frequent state updates must not rebuild the form");
  assert.equal(root.generation, generation);
  assert.equal(root.activeElement, select, "focus and open dropdown must survive updates");

  // 2./3. The user types another sensor: patched in place, no rebuild, focus and edit kept.
  panel._onInput({ type: "input", composedPath: () => [{ dataset: { source: "hot_water_temperature_entity", picker: "hot_water_temperature_entity" }, value: "sensor.tank2", type: "text" }] });
  panel._render();
  assert.equal(root.fullWrites, writes, "typing never rebuilds the form");
  assert.equal(root.activeElement, select, "focus stays in the edited field");
  for (let tick = 27; tick <= 40; tick += 1) update(panel, tick);
  assert.equal(root.fullWrites, writes);
  assert.equal(panel._sourceDraft.hot_water_temperature_entity, "sensor.tank2", "unsaved edit is kept");
  assert.equal(panel._sourceDirty("hot_water"), true, "save stays enabled for unsaved edits");
  assert.equal(panel._sourceDirty("pumpsteer"), false, "the PumpSteer form is not affected");

  // 4. The WaterSteer tab keeps the unsaved edit and refreshes live values in place.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "view", value: "hot_water" } }] });
  panel._render();
  assert.doesNotMatch(root.innerHTML, /id="ps-source-hot_water_temperature_entity"/);
  assert.match(root.innerHTML, /id="hw-open-settings"/);
  const tabWrites = root.fullWrites;
  const status = root.querySelector('[data-hw-live="status"]');
  assert.ok(status, "live status container exists");
  update(panel, 41, { tank: 47.3, status: "holding" });
  assert.match(status.innerHTML, /47,3 °C/);
  assert.match(status.innerHTML, /Väntar på lägre pris/);
  assert.equal(root.fullWrites, tabWrites);
  await panel._onClick({ composedPath: () => [{ dataset: { action: "view", value: "hot_water_settings" } }] });
  panel._render();
  assert.equal(panel._sourceDraft.hot_water_temperature_entity, "sensor.tank2", "draft survives tab changes");

  // 5. Disabling hides the sensor fields; enabling shows them again.
  root.querySelector("#ps-source-hot_water_enabled").focus();
  panel._onInput({ type: "change", composedPath: () => [{ dataset: { source: "hot_water_enabled" }, checked: false, type: "checkbox" }] });
  panel._render();
  assert.doesNotMatch(root.innerHTML, /id="ps-source-hot_water_temperature_entity"/);
  assert.equal(root.activeElement?.key, "#ps-source-hot_water_enabled");
  const disabledWrites = root.fullWrites;
  for (let tick = 42; tick <= 45; tick += 1) update(panel, tick);
  assert.equal(root.fullWrites, disabledWrites);
  panel._onInput({ type: "change", composedPath: () => [{ dataset: { source: "hot_water_enabled" }, checked: true, type: "checkbox" }] });
  panel._render();
  assert.match(root.innerHTML, /id="ps-source-hot_water_temperature_entity"/);
};

scenarios.save_and_reset = async () => {
  let saved = null;
  const panel = makePanel({
    ws: {
      "pumpsteer/hot_water/config/save": (msg) => {
        saved = msg;
        return { success: true, values: { ...msg.values } };
      },
      "pumpsteer/config/save": () => { throw new Error("the PumpSteer form must not be saved"); },
    },
  });
  panel._view = "hot_water_settings";
  await panel._loadSourceConfig();
  await settle();
  panel._render();
  const root = panel.shadowRoot;
  assert.match(root.innerHTML, /data-action="sources-save" data-scope="hot_water" disabled/);
  // An unsaved edit in the PumpSteer form must survive the WaterSteer reset and save.
  panel._onInput({ type: "input", composedPath: () => [{ dataset: { source: "electricity_price_entity" }, value: "sensor.price2", type: "text" }] });
  panel._onInput({ type: "input", composedPath: () => [{ dataset: { source: "hot_water_temperature_entity" }, value: "sensor.tank2", type: "text" }] });
  panel._render();
  update(panel, 3);
  assert.equal(panel._sourceDirty("hot_water"), true);
  await panel._onClick({ composedPath: () => [{ dataset: { action: "sources-reset", scope: "hot_water" } }] });
  panel._render();
  assert.equal(panel._sourceDraft.hot_water_temperature_entity, "sensor.tank");
  assert.equal(panel._sourceDraft.electricity_price_entity, "sensor.price2", "the other form keeps its edit");
  assert.match(root.innerHTML, /data-action="sources-save" data-scope="hot_water" disabled/);
  panel._onInput({ type: "input", composedPath: () => [{ dataset: { source: "hot_water_temperature_entity" }, value: "sensor.tank2", type: "text" }] });
  await panel._onClick({ composedPath: () => [{ dataset: { action: "sources-save", scope: "hot_water" } }] });
  panel._render();
  assert.equal(saved.values.hot_water_temperature_entity, "sensor.tank2");
  assert.ok(Object.keys(saved.values).every((key) => key.startsWith("hot_water_")), "only WaterSteer fields are sent");
  assert.ok(Object.keys(saved.expected).every((key) => key.startsWith("hot_water_")));
  assert.equal(panel._sourceSnapshot.hot_water_temperature_entity, "sensor.tank2");
  assert.equal(panel._sourceSnapshot.electricity_price_entity, "sensor.price", "the other form stays unsaved");
  assert.equal(panel._sourceDraft.electricity_price_entity, "sensor.price2");
  assert.equal(panel._sourceDirty("pumpsteer"), true);
  assert.match(root.innerHTML, /WaterSteer-inställningarna har sparats/);
  assert.match(root.innerHTML, /data-action="sources-save" data-scope="hot_water" disabled/);
  // The save result is not shown in the PumpSteer form.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "view", value: "sources" } }] });
  panel._render();
  assert.doesNotMatch(root.innerHTML, /WaterSteer-inställningarna har sparats/);
};

scenarios.loading_and_non_admin = async () => {
  const panel = makePanel({ admin: false });
  panel._render();
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /Aktivera WaterSteer/);
  assert.match(panel.shadowRoot.innerHTML, /data-hw-live="status"/);
  const writes = panel.shadowRoot.fullWrites;
  for (let tick = 1; tick <= 10; tick += 1) update(panel, tick);
  assert.equal(panel.shadowRoot.fullWrites, writes);
  // Unavailable status entity: explain instead of failing.
  panel._hass.states[ENTITIES.dhw_status] = { state: "unavailable", attributes: {} };
  panel._render();
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /undefined|NaN/);
};


scenarios.plan_learning = async () => {
  const panel = await chartPanel(planPayload());
  const html = liveHtml(panel, "plan");
  assert.match(html, /konfidens når 50 % \(nu 0 %\)/);
  for (const v of ["41°", "46°", "51°", "56°"]) assert.ok(html.includes(v), `threshold ${v} from backend`);
  assert.doesNotMatch(html, /data-series="forecast"/, "no invented forecast while learning");
  assert.doesNotMatch(html, /hw-band hw-window/);
  assert.doesNotMatch(html, /hw-band hw-hold/);
  assert.equal(count(html, /class="hw-price"/g), 12, "12 hourly slots in the next 12 h");
  assert.match(html, /hw-marker/, "current measured temperature shown");
  assert.doesNotMatch(html, /NaN|undefined/);
  assert.match(panel.shadowRoot.innerHTML, /WaterSteer – plan/);
  assert.match(panel.shadowRoot.innerHTML, /WaterSteer – historik/);
};

scenarios.plan_ready = async () => {
  const panel = await chartPanel(planPayload({ ready: true, block: true }));
  const html = liveHtml(panel, "plan");
  assert.match(html, /data-series="forecast"/);
  assert.match(html, /data-series="baseline"/);
  assert.match(html, /hw-band hw-window/);
  assert.match(html, /hw-band hw-hold/);
  assert.match(html, /16:00–17:00/, "window shown in Home Assistant time zone");
  assert.match(html, /Blockering \(rådgivande\)/);
  assert.match(html, /hw-heat-step/);
  const tip = panel._hwModels.plan.describe(NOW + 3.5 * HOUR);
  assert.match(tip, /Elpris/);
  assert.match(tip, /Prognos/);
  assert.match(tip, /Föreslaget uppvärmningsfönster/);
  // 6 h and 24 h views.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "hw-plan-range", value: "6" } }] });
  panel._render();
  assert.equal(count(liveHtml(panel, "plan"), /class="hw-price"/g), 6);
  await panel._onClick({ composedPath: () => [{ dataset: { action: "hw-plan-range", value: "24" } }] });
  panel._render();
  assert.equal(count(liveHtml(panel, "plan"), /class="hw-price"/g), 24);
};

scenarios.plan_quarter_prices_with_gap = async () => {
  const prices = slots(NOW, 96, 15, (i) => 0.5 + (i % 8) / 10, [5, 6]);
  const panel = await chartPanel(planPayload({ prices }));
  const html = liveHtml(panel, "plan");
  assert.equal(count(html, /class="hw-price"/g), 46, "missing intervals are never fabricated");
};

scenarios.plan_short_coverage = async () => {
  const panel = await chartPanel(planPayload({ prices: slots(NOW, 4, 60) }));
  assert.match(liveHtml(panel, "plan"), /Validerade elpriser finns till 17:00/);
  const none = await chartPanel(planPayload({ prices: [] }));
  assert.match(liveHtml(none, "plan"), /Inga validerade framtida elpriser/);
};

scenarios.plan_dst = async () => {
  NOW = Date.UTC(2026, 9, 24, 22, 0); // 00:00 CEST, clocks fall back at 01:00 UTC.
  try {
    const panel = await chartPanel(planPayload({ prices: slots(Date.UTC(2026, 9, 24, 22, 0), 25, 60) }));
    await panel._onClick({ composedPath: () => [{ dataset: { action: "hw-plan-range", value: "6" } }] });
    panel._render();
    const html = liveHtml(panel, "plan");
    const ticks = html.split('class="ticks hw-ticks">')[1].split("</div>")[0];
    const labels = [...ticks.matchAll(/%">(?:<b>[^<]*<\/b> )?(\d\d)</g)].map((m) => m[1]);
    assert.deepEqual(labels, ["00", "01", "02", "02", "03", "04"], `labels ${labels}`);
    assert.equal(count(html, /class="hw-price"/g), 6);
  } finally {
    NOW = Date.UTC(2026, 11, 15, 12, 0);
  }
};

function historyRows(points) {
  return points.map(([hoursAgo, s]) => ({ s, lu: (NOW - hoursAgo * HOUR) / 1000 }));
}

scenarios.history = async () => {
  const history = {
    "sensor.tank": historyRows([[24, "48"], [10, "47.5"], [9, "unavailable"], [8.5, "47.4"], [6, "47"], [5, "52"], [4.5, "54"], [2, "53"]]),
    "sensor.dhw_power": historyRows([[24, "0"], [8, "51"], [7.9, "0"], [7, "50"], [6, "1800"], [4.6, "20"]]),
    "sensor.price": historyRows([[24, "1.0"], [6, "0.4"], [4, "2.5"]]),
    [ENTITIES.dhw_block_requested]: historyRows([[24, "off"], [4, "on"], [3, "off"]]),
    [ENTITIES.dhw_extra_requested]: historyRows([[24, "off"]]),
    [ENTITIES.dhw_confidence]: historyRows([[24, "0"], [1, "14"]]),
  };
  const panel = await chartPanel(planPayload(), history);
  const call = panel._calls.find((c) => c.type === "history/history_during_period");
  assert.deepEqual(call.entity_ids.sort(), ["sensor.tank", "sensor.dhw_power", "sensor.price", ENTITIES.dhw_block_requested, ENTITIES.dhw_extra_requested, ENTITIES.dhw_confidence].sort());
  assert.equal(call.no_attributes, true);
  const html = liveHtml(panel, "history");
  const tank = html.match(/data-series="tank" d="([^"]+)"/)[1];
  assert.equal(count(tank, /M/g), 2, "unavailable reading leaves a gap");
  // 50 W is not active, 1800 W and 51 W are.
  assert.equal(count(html, /hw-band hw-active"/g), 2);
  assert.match(html, /Senaste produktionsstart <b>07:00<\/b>/);
  assert.match(html, /Avsvalning efteråt <b>−0,22 °C\/h<\/b>/);
  assert.match(html, /Uppvärmning <b>\+7,0 °C/);
  assert.match(html, /Blockering begärd <b>1,0 h<\/b>/);
  assert.match(html, /Snittpris under blockering <b>2,50<\/b>/);
  assert.match(html, /0 % → 14 %/);
  assert.match(html, /\(kW\)/);
  const tip = panel._hwModels.history.describe(NOW - 3.5 * HOUR);
  assert.match(tip, /Blockering begärd/);
  assert.match(tip, /53,0|54,0/);
  assert.doesNotMatch(html, /NaN|undefined/);
};

scenarios.history_missing_and_source_change = async () => {
  let payload = planPayload();
  const calls = [];
  const panel = makePanel({ ws: {
    "pumpsteer/hot_water/plan": () => payload,
    "history/history_during_period": (msg) => { calls.push(msg.entity_ids); return {}; },
  } });
  panel._render();
  await settle();
  panel._render();
  await settle();
  panel._render();
  assert.match(liveHtml(panel, "history"), /Ingen historik för tanktemperaturen/);
  assert.equal(calls.length, 1);
  for (let tick = 1; tick <= 5; tick += 1) update(panel, tick);
  await settle();
  assert.equal(calls.length, 1, "history is not refetched on every state update");
  payload = planPayload({ sources: { temperature: "sensor.tank2" } });
  panel._hwPlanFetchedAt = 0;
  update(panel, 6);
  await settle();
  panel._render();
  await settle();
  assert.equal(calls.length, 2);
  assert.ok(calls[1].includes("sensor.tank2"));
};

scenarios.production_kw_threshold = async () => {
  const panel = makePanel();
  panel._hass.states["sensor.dhw_power"].attributes.unit_of_measurement = "kW";
  panel._hwPlan = planPayload();
  panel._hwHist = { t0: NOW - 24 * HOUR, t1: NOW, ids: panel._hwHistoryEntities(), error: false, rows: {
    "sensor.dhw_power": [{ t: NOW - 5 * HOUR, s: "0.05" }, { t: NOW - 4 * HOUR, s: "0.051" }, { t: NOW - 3 * HOUR, s: "0" }],
  } };
  const html = panel._hwHistoryChart(panel._hwHist);
  assert.equal(count(html, /hw-band hw-active"/g), 1, "0.05 kW equals 50 W and is not active");
};

scenarios.plan_fallback = async () => {
  const panel = await chartPanel({ ...planPayload(), available: false, reason: "fallback", fallback_reason: "invalid_temperature", forecast: null, plan: null });
  const html = liveHtml(panel, "plan");
  assert.match(html, /Optimeringen är pausad/);
  assert.doesNotMatch(html, /data-series="forecast"|hw-window|hw-hold/);
};

scenarios.history_auto_refresh = async () => {
  // The tab must refresh history on its own, without the panel-wide timer.
  const start = NOW;
  let version = 0;
  const calls = [];
  const panel = makePanel({ ws: {
    "pumpsteer/hot_water/plan": () => planPayload(),
    "history/history_during_period": (msg) => {
      calls.push(msg);
      version += 1;
      return { "sensor.tank": [{ s: String(40 + version), lu: (NOW - HOUR) / 1000 }] };
    },
  } });
  try {
    await panel._loadSourceConfig();
    for (let i = 0; i < 3; i += 1) { panel._render(); await settle(); }
    const root = panel.shadowRoot;
    assert.equal(calls.length, 1);
    assert.match(liveHtml(panel, "history"), /41,0|41°|data-series="tank"/);
    const select = root.querySelector("#hw-hist-range-24");
    select.focus();
    const writes = root.fullWrites;
    NOW = start + 4 * 60000;
    for (let tick = 1; tick <= 5; tick += 1) { update(panel, tick); await settle(); }
    assert.equal(calls.length, 1, "no Recorder request before the refresh interval");
    NOW = start + 5 * 60000 + 1000;
    update(panel, 6);
    await settle();
    update(panel, 7);
    await settle();
    assert.equal(calls.length, 2, "history refreshes after five minutes");
    assert.equal(panel._hwHist.t1, start + 5 * 60000 + 1000, "the chart window moves forward");
    assert.equal(panel._hwHist.rows["sensor.tank"][0].s, "42");
    assert.equal(root.fullWrites, writes, "refresh never rebuilds the tab");
    assert.equal(root.activeElement, select, "focus survives a history refresh");
    // Plan chart and live status keep updating independently.
    update(panel, 8, { tank: 44.4, status: "holding" });
    assert.match(root.querySelector('[data-hw-live="status"]').innerHTML, /44,4 °C/);
  } finally {
    NOW = start;
  }
};

scenarios.history_no_overlap_and_late_response = async () => {
  const pending = [];
  const panel = makePanel({ ws: {
    "pumpsteer/hot_water/plan": () => planPayload(),
    "history/history_during_period": (msg) => new Promise((resolve) => pending.push({ msg, resolve })),
  } });
  for (let i = 0; i < 3; i += 1) { panel._render(); await settle(); }
  assert.equal(pending.length, 1);
  for (let tick = 1; tick <= 5; tick += 1) { update(panel, tick); await settle(); }
  assert.equal(pending.length, 1, "same request is never started twice");
  // The user switches to 12 h while the 24 h request is still running.
  await panel._onClick({ composedPath: () => [{ dataset: { action: "hw-hist-range", value: "12" } }] });
  panel._render();
  await settle();
  assert.equal(pending.length, 2, "a range change supersedes the running request");
  const span = (p) => Date.parse(p.msg.end_time) - Date.parse(p.msg.start_time);
  assert.equal(span(pending[1]), 12 * HOUR);
  pending[1].resolve({ "sensor.tank": [{ s: "50", lu: (NOW - HOUR) / 1000 }] });
  await settle();
  pending[0].resolve({ "sensor.tank": [{ s: "30", lu: (NOW - HOUR) / 1000 }] });
  await settle();
  panel._render();
  assert.equal(panel._hwHist.t1 - panel._hwHist.t0, 12 * HOUR, "late 24 h response is discarded");
  assert.equal(panel._hwHist.rows["sensor.tank"][0].s, "50");
  for (let tick = 6; tick <= 8; tick += 1) { update(panel, tick); await settle(); }
  assert.equal(pending.length, 2);
};

scenarios.history_entry_change = async () => {
  const calls = [];
  const panel = makePanel({ ws: {
    "pumpsteer/hot_water/plan": (msg) => ({ ...planPayload(), entry_id: msg.entry_id }),
    "history/history_during_period": (msg) => { calls.push(msg); return {}; },
  } });
  panel._entries.push({ ...panel._entries[0], entry_id: "two", title: "Second" });
  for (let i = 0; i < 3; i += 1) { panel._render(); await settle(); }
  assert.equal(calls.length, 1);
  await panel._onClick({ composedPath: () => [{ dataset: { action: "entry", value: "1" } }] });
  for (let i = 0; i < 3; i += 1) { panel._render(); await settle(); }
  assert.equal(calls.length, 2, "entry change invalidates the history cache");
};


function diagnosticsFixture({ intent = "normal", planValid = true, optimization = null, validUntil = null, generatedAt = NOW } = {}) {
  return {
    schema_version: 1, generation: 4, generated_at: new Date(generatedAt).toISOString(),
    decision_timestamp: new Date(generatedAt).toISOString(), calculated: planValid, plan_valid: planValid,
    discarded_by_finalize: null,
    validity: { diagnostics_max_age_seconds: 300, request_validity_seconds: 90, request_valid_until: validUntil },
    limits: { absolute_minimum: 40, comfort_minimum: 45, normal_target: 50, precharge_target: 55, minimum_confidence: 50, temperature_change_max_age_seconds: 7200, production_report_max_age_seconds: 7200, hygiene_report_max_age_seconds: 7200 },
    demand_risk: 0.125,
    optimization: optimization || { active: false, kind: null },
    inputs: {
      temperature: { value: 52, reason: "ok", report_age_seconds: 12, changed_age_seconds: 5400 },
      production: { value: null, reason: "invalid_unit", report_age_seconds: 30, reporting_mode: "periodic" },
      hygiene: { status: "unverified", reason: "not_configured", report_age_seconds: null },
    },
    thermal: {
      loss_confidence: 40, heating_confidence: 60, limited_by: ["passive_hours"],
      confidence_factors: { passive_hours: [9.6, 24], passive_runs: [5, 3], hours_factor: 0.4 },
      effective_loss_c_per_hour: 0.55, learned: { passive_loss_c_per_hour: 0.42 }, heating_rate_c_per_hour: 6.04,
      observation_count: 300, observation_hours: 40, passive_segment_count: 5, heating_segment_count: 3, loss_model: "newton",
    },
    usage: { confidence: 30, relevant_observed_days: 2, required_days: 7, profile_day_type: "weekday", demand_level: "low" },
    margin: { minutes: 310.5, confidence: 40, source: "passive", reason: "usage_confidence_low", usage_adjusted: false },
    price: {
      source: { reason: "tomorrow_prices_unavailable", slot_count: 12, current_price: 1.2 },
      planner: { status: "learning", reason: "autonomy_confidence_below_minimum", next_charge: null, charge_end: null, peak: { detected: false } },
    },
    trace: [
      { stage: "input_validation", intent: null, reason: "ok" },
      { stage: "horizon", intent: "hold", reason: "safe_to_hold_for_price_plan", changed_intent: false, changed_reason: false },
      { stage: "input_guard", intent: intent, reason: "insufficient_confidence", changed_intent: intent !== "hold", changed_reason: true },
      { stage: "arbitration", intent: intent, reason: "insufficient_confidence", changed_intent: false, changed_reason: false },
      { stage: "finalize", intent: intent, reason: "insufficient_confidence", changed_intent: false, changed_reason: false },
    ],
    decision_stage: "input_guard", intent_stage: "input_guard",
    safety: { force_latched: false, hold_minutes: 0, max_hold_hours: 6, warnings: [] },
    charge: { active_intent: null, assist_after_minutes: 45, start_delay_minutes: 20 },
    output: {
      decision: { intent, status: intent === "hold" ? "holding" : "learning", reason: "insufficient_confidence" },
      requested: { kind: intent === "hold" ? "block" : "none", block: intent === "hold", extra_hot_water: false, valid_until: validUntil },
      command: null, readback: null, observed_production: false, physical_control: "not_confirmed",
    },
  };
}

async function debugPanel({ enabled = true, payload, ws = {} } = {}) {
  const panel = makePanel({ enabled, ws: { "pumpsteer/hot_water/plan": () => payload, ...ws } });
  panel._view = "debug";
  for (let i = 0; i < 3; i += 1) { panel._render(); await settle(); }
  return panel;
}

const withDiagnostics = (diagnostics, extra = {}) => ({ ...planPayload(), diagnostics, diagnostics_reason: null, ...extra });

scenarios.debug_hot_water_section = async () => {
  const panel = await debugPanel({ payload: withDiagnostics(diagnosticsFixture()) });
  const html = panel.shadowRoot.innerHTML;
  assert.match(html, /WaterSteer – beslutsunderlag/);
  assert.match(html, /Varför optimering inte sker/);
  assert.match(html, /Priskälla: tomorrow_prices_unavailable/);
  assert.match(html, /Prisplanerare: learning – autonomy_confidence_below_minimum/);
  assert.match(html, /Confidence begränsas av: passive_hours/);
  assert.match(html, /Indata production: invalid_unit/);
  assert.doesNotMatch(html, /Indata hygiene/, "an unconfigured signal is not an obstacle");
  assert.match(html, /Steg som avgjorde beslutet: input_guard – insufficient_confidence/);
  assert.equal(count(html, /class="hw-debug-changed"/), 1, "only the stage that changed is marked");
  for (const stage of ["input_validation", "horizon", "input_guard", "arbitration", "finalize"]) assert.ok(html.includes(`<td>${stage}</td>`));
  // Every step from calculation to confirmed physical control, side by side.
  for (const label of ["Beräknat beslut", "Publicerat beslut", "Begärd styrning", "Skickat kommando", "Återläst läge", "Observerad produktion", "Fysisk styrning"]) {
    assert.ok(html.includes(label), label);
  }
  assert.match(html, /inget \(endast rådgivande\)/);
  assert.match(html, /ej bekräftad/);
  assert.match(html, /Återläst läge<\/span><strong>saknas/, "missing values are named, not blank");
  assert.match(html, /Styrbegäran gäller.*90 s/s);
  assert.match(html, /Diagnostikens ålder.*0 s \/ 300 s/s);
  // Price source and planner are separate rows.
  assert.match(html, /Priskälla<\/span><strong>tomorrow_prices_unavailable · 12 prisintervall/);
  assert.match(html, /Prisplanerare<\/span><strong>learning · autonomy_confidence_below_minimum/);
  // Learning and margin readable without the raw JSON.
  assert.match(html, /Uppvärmningshastighet<\/span><strong>6.04 °C\/h/);
  assert.match(html, /Observationer<\/span><strong>300 · 40 h/);
  assert.match(html, /Passiva timmar<\/span><strong>9.6 \/ 24 h/);
  assert.match(html, /Uppvärmningscykler<\/span><strong>3/);
  assert.match(html, /Marginal<\/span><strong>310.5 min/);
  assert.match(html, /Datatäckning förbrukning<\/span><strong>30 % \(2\/7 weekday\)/);
  // Both temperature ages: a recent report does not hide an old value.
  assert.match(html, /last_changed\)<\/span><strong>5400 s \/ 7200 s/);
  assert.match(html, /last_reported\)<\/span><strong>12 s/);
  assert.match(html, /Produktion<\/span><strong>saknas · invalid_unit · periodic · 30 s \/ 7200 s/);
  // Grouped, expandable sections.
  assert.ok(count(html, /<details/g) >= 8, "sections are expandable");
  assert.match(html, /<details data-debug-section="hw_chain" open><summary><strong>Beslutskedja/);
  assert.doesNotMatch(html, /undefined|NaN|\[object Object\]/);
  assert.equal(panel._calls.filter((c) => c.type === "pumpsteer/hot_water/plan").length, 1, "existing plan call, fetched once");
};

scenarios.debug_hot_water_optimisation_kinds = async () => {
  const cases = [
    ["hold", "price_wait", /begär att varmvattenproduktion väntar på billigare el/],
    ["heat", "economic_charge", /beslutet är att ladda i ett valt billigt prisfönster/],
    ["precharge", "economic_preheat", /beslutet är att förvärma inför en pristopp/],
  ];
  for (const [intent, kind, text] of cases) {
    const panel = await debugPanel({ payload: withDiagnostics(diagnosticsFixture({ intent, optimization: { active: true, kind } })) });
    const html = panel.shadowRoot.innerHTML;
    assert.match(html, new RegExp(`data-hw-debug-kind="${kind}"`));
    assert.match(html, text);
    assert.doesNotMatch(html, /Varför optimering inte sker/);
  }
};

scenarios.debug_hot_water_production_is_not_claimed = async () => {
  for (const [intent, kind] of [["heat", "economic_charge"], ["precharge", "economic_preheat"]]) {
    const diagnostics = diagnosticsFixture({ intent, optimization: { active: true, kind } });
    diagnostics.output.requested = { kind: "none", block: false, extra_hot_water: false, valid_until: null };
    diagnostics.output.observed_production = null;
    const html = (await debugPanel({ payload: withDiagnostics(diagnostics) })).shadowRoot.innerHTML;
    // The decision is named as a decision; production is never asserted.
    assert.doesNotMatch(html, /laddas nu|förvärms\b|produceras/);
    assert.match(html, /Om produktion faktiskt sker visas under Observerad produktion/);
    assert.match(html, /Tillåten produktion<\/span><strong>ja/);
    assert.match(html, /Begärd extra produktion<\/span><strong>nej/);
    assert.match(html, /Observerad produktion<\/span><strong>saknas/);
  }
};

scenarios.debug_hot_water_expired_request_is_history = async () => {
  const hold = (validUntil) => diagnosticsFixture({ intent: "hold", optimization: { active: true, kind: "price_wait" }, validUntil });
  const current = (await debugPanel({ payload: withDiagnostics(hold(new Date(NOW + 60000).toISOString())) })).shadowRoot.innerHTML;
  assert.match(current, /data-hw-debug-summary="optimizing"/);
  assert.match(current, /Styrbegäran<\/span><strong>giltig till/);
  for (const [validUntil, state] of [
    [new Date(NOW - 1000).toISOString(), /har gått ut – gäller inte längre/],
    [null, /saknar giltighetstid – gäller inte/],
    ["not-a-time", /saknar giltighetstid – gäller inte/],
  ]) {
    const html = (await debugPanel({ payload: withDiagnostics(hold(validUntil)) })).shadowRoot.innerHTML;
    assert.match(html, /data-hw-debug-summary="historical"/);
    assert.match(html, /Tidigare beslut, styrbegäran gäller inte längre/);
    assert.doesNotMatch(html, /data-hw-debug-summary="optimizing"/);
    assert.match(html, state);
    assert.doesNotMatch(html, /giltig till/);
    // The earlier decision stays visible as decision history.
    assert.match(html, /Publicerat beslut<\/span><strong>hold/);
    assert.match(html, /Tillåten produktion<\/span><strong>saknas/);
  }
  // A request that expires while the page is open turns into history on the
  // next clock tick, without any new sensor event.
  const live = await debugPanel({ payload: withDiagnostics(hold(new Date(NOW + 20000).toISOString())) });
  assert.match(live.shadowRoot.innerHTML, /data-hw-debug-summary="optimizing"/);
  const saved = NOW;
  NOW += 30000;
  live._render();
  NOW = saved;
  assert.match(live.shadowRoot.innerHTML, /data-hw-debug-summary="historical"/);
};

scenarios.debug_sections_keep_user_state = async () => {
  const panel = await debugPanel({ payload: withDiagnostics(diagnosticsFixture()) });
  const root = panel.shadowRoot;
  assert.match(root.innerHTML, /data-debug-section="hw_chain" open>/);
  assert.match(root.innerHTML, /data-debug-section="hw_learning">/);
  // The user closes the chain and opens learning and the raw attributes.
  panel._onDebugToggle({ target: { dataset: { debugSection: "hw_chain" }, open: false } });
  panel._onDebugToggle({ target: { dataset: { debugSection: "hw_learning" }, open: true } });
  panel._onDebugToggle({ target: { dataset: { debugSection: "all_attributes" }, open: true } });
  const writes = root.fullWrites;
  const saved = NOW;
  for (let tick = 1; tick <= 4; tick += 1) {
    NOW += 16000;
    update(panel, tick);
    await settle();
  }
  assert.ok(root.fullWrites > writes, "automatic updates rebuilt the view");
  assert.match(root.innerHTML, /data-debug-section="hw_chain">/, "closed section stays closed");
  assert.match(root.innerHTML, /data-debug-section="hw_learning" open>/, "opened section stays open");
  assert.match(root.innerHTML, /data-debug-section="all_attributes" open>/);
  NOW = saved;

  // Ages move with the clock alone: the timer renders without sensor events.
  const timers = [];
  const realSetInterval = globalThis.setInterval;
  const realClearInterval = globalThis.clearInterval;
  globalThis.setInterval = (fn, ms) => { timers.push({ fn, ms }); return timers.length; };
  globalThis.clearInterval = () => {};
  const clock = await debugPanel({ payload: withDiagnostics(diagnosticsFixture()) });
  clock.connectedCallback();
  globalThis.setInterval = realSetInterval;
  globalThis.clearInterval = realClearInterval;
  const tick = timers.find((timer) => timer.ms === 15000);
  assert.ok(tick, "a 15-second Debug timer exists");
  assert.match(clock.shadowRoot.innerHTML, /Diagnostikens ålder.*0 s \/ 300 s/s);
  let scheduled = 0;
  clock._scheduleRender = () => { scheduled += 1; clock._render(); };
  NOW += 45000;
  tick.fn();
  assert.equal(scheduled, 1);
  assert.match(clock.shadowRoot.innerHTML, /Diagnostikens ålder.*45 s \/ 300 s/s);
  clock._view = "overview";
  tick.fn();
  assert.equal(scheduled, 1, "the timer only renders the Debug view");
  NOW = saved;
  clock.disconnectedCallback?.call({ ...clock, _resetLiveControls() {} });
};

scenarios.debug_hot_water_missing_stale_and_disabled = async () => {
  const stale = await debugPanel({ payload: { ...planPayload(), diagnostics: null, diagnostics_reason: "stale" } });
  assert.match(stale.shadowRoot.innerHTML, /Ingen diagnostik för det aktuella beslutet: diagnostiken är äldre än fem minuter/);
  const fallback = await debugPanel({ payload: withDiagnostics(diagnosticsFixture({ planValid: false })) });
  assert.match(fallback.shadowRoot.innerHTML, /Ingen giltig plan: reservläge/);

  // A cached answer that passes its age limit is no longer shown as current.
  const aging = await debugPanel({ payload: withDiagnostics(diagnosticsFixture()) });
  assert.match(aging.shadowRoot.innerHTML, /Beslutskedja/);
  const saved = NOW;
  NOW += 6 * 60000;
  aging._render();
  assert.doesNotMatch(aging.shadowRoot.innerHTML, /Beslutskedja/);
  assert.match(aging.shadowRoot.innerHTML, /data-hw-debug-state="stale"/);
  NOW = saved;

  // An expired control request is named as such.
  const expired = await debugPanel({ payload: withDiagnostics(diagnosticsFixture({ intent: "hold", optimization: { active: true, kind: "price_wait" }, validUntil: new Date(NOW - 1000).toISOString() })) });
  assert.match(expired.shadowRoot.innerHTML, /har gått ut – gäller inte längre/);
  const valid = await debugPanel({ payload: withDiagnostics(diagnosticsFixture({ intent: "hold", optimization: { active: true, kind: "price_wait" }, validUntil: new Date(NOW + 60000).toISOString() })) });
  assert.match(valid.shadowRoot.innerHTML, /giltig till/);

  // A failed refresh never leaves the previous answer on screen.
  let fail = false;
  const failing = await debugPanel({ ws: { "pumpsteer/hot_water/plan": () => { if (fail) throw new Error("ws down"); return withDiagnostics(diagnosticsFixture()); } } });
  assert.match(failing.shadowRoot.innerHTML, /Beslutskedja/);
  fail = true;
  const savedError = console.error;
  console.error = () => {};
  NOW += 61000;
  update(failing, 7); // A new published decision triggers a refresh.
  for (let i = 0; i < 3; i += 1) { failing._render(); await settle(); }
  console.error = savedError;
  NOW = saved;
  assert.equal(failing._hwPlanError, true);
  assert.doesNotMatch(failing.shadowRoot.innerHTML, /Beslutskedja/);
  assert.match(failing.shadowRoot.innerHTML, /data-hw-debug-state="error"/);

  const disabled = await debugPanel({ enabled: false, payload: planPayload() });
  assert.doesNotMatch(disabled.shadowRoot.innerHTML, /WaterSteer – beslutsunderlag/);
  assert.equal(disabled._calls.filter((c) => c.type === "pumpsteer/hot_water/plan").length, 0, "no plan call when the module is off");
};

scenarios.debug_export_hot_water = async () => {
  const diagnostics = diagnosticsFixture();
  diagnostics.inputs.temperature.reason = "sensor.secret_tank";
  const payload = withDiagnostics(diagnostics);
  const panel = await debugPanel({ payload });
  const snapshot = panel._buildDebugSnapshot(null, payload);
  assert.equal(snapshot.hot_water.enabled, true);
  assert.equal(snapshot.hot_water.diagnostics.decision_stage, "input_guard");
  assert.equal(snapshot.hot_water.diagnostics.trace.length, 5);
  assert.equal(snapshot.hot_water.diagnostics.inputs.temperature.reason, "[entity]");
  const text = JSON.stringify(snapshot.hot_water);
  assert.doesNotMatch(text, /sensor\.(tank|dhw_power|price)/, "no source entity IDs");
  const other = panel._buildDebugSnapshot(null, { ...payload, entry_id: "two" });
  assert.equal(other.hot_water.diagnostics, null, "never another installation's diagnostics");
  // A failed fresh read is reported, and the cached answer is not exported.
  const failed = panel._buildDebugSnapshot(null, "request_failed");
  assert.equal(failed.hot_water.diagnostics, null);
  assert.equal(failed.hot_water.diagnostics_reason, "request_failed");
  const old = panel._buildDebugSnapshot(null, withDiagnostics(diagnosticsFixture({ generatedAt: NOW - 6 * 60000 })));
  assert.equal(old.hot_water.diagnostics, null);
  assert.equal(old.hot_water.diagnostics_reason, "stale");
  const off = await debugPanel({ enabled: false, payload });
  assert.equal(off._buildDebugSnapshot(null, payload).hot_water, undefined);
};

const name = process.argv[2];
const selected = name ? [name] : Object.keys(scenarios);
for (const key of selected) {
  if (!scenarios[key]) throw new Error(`unknown scenario ${key}`);
  await scenarios[key]();
}
console.log(`ok ${selected.join(",")}`);
