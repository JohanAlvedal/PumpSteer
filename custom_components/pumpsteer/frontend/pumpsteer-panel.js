/*
 * PumpSteer sidebar panel.
 *
 * Display only: reads PumpSteer entities, calls the normal number/switch
 * services for settings, and reads long-term statistics for the savings
 * chart. No build step, no external dependencies, fully local.
 */

// Mirrors settings.py (COMFORT_FLOOR_BY_AGGRESSIVENESS, PREHEAT_HEADROOM_BY_AGGRESSIVENESS,
// RAMP_SCALE, RAMP_MIN/MAX_MINUTES, RAMP_OUT_FACTOR, HOLIDAY_TEMP). Help text only.
const COMFORT_DROP = [0, 0.5, 1.0, 1.5, 2.0, 3.0];
const PREHEAT_HEADROOM = [0, 0.3, 0.5, 0.7, 1.0, 1.5];
const RAMP = { scale: 6, min: 15, max: 60, outFactor: 0.5 };
const HOLIDAY_TEMP = 17;

const TEXT = {
  sv: {
    title: "PumpSteer",
    toPump: "Till värmepumpen",
    realOut: "Verklig ute",
    indoor: "Inomhus",
    target: "Mål",
    priceNow: "Elpris nu",
    outlook: "Väderutsikt",
    nightMin: "Natt min",
    next24: "Närmaste dygnet",
    cheap: "Billigt",
    normal: "Normalt",
    expensive: "Dyrt",
    plan: "Förväntad åtgärd",
    planBrake: "broms",
    planPreheat: "förvärmning möjlig",
    planNormal: "normal",
    noPlan: "Ingen prisplan ännu – väntar på nästa uppdatering.",
    why: "Varför?",
    savings: "Uppskattad besparing (beta)",
    savingsSub: "Uppskattning av värdet av att flytta värme från dyra till billiga timmar, jämfört med dagens snittpris. Påverkar inte styrningen.",
    savedIn: "Sparat",
    perDay: "Snitt per dag",
    total: "Totalt sedan start",
    shifted: "Bromsad energi",
    d7: "7 d",
    d30: "30 d",
    year: "År",
    rangeName: { 7: "senaste 7 dagarna", 30: "senaste 30 dagarna", 365: "senaste året" },
    noStats: "Ingen statistik ännu. Home Assistant sammanställer den en gång i timmen.",
    collecting: "Samlar data – staplarna fylls på dag för dag. Besparing uppstår bara när PumpSteer bromsar eller förvärmer.",
    estimateNote: "Uppskattning, inte mätning. Justera kWh per °C och timme under integrationens alternativ.",
    settings: "Inställningar",
    aggressiveness: "Aggressivitet",
    aggrNames: ["Av – bara komfort", "Mycket försiktig", "Försiktig", "Balanserad", "Sparsam", "Max besparing"],
    preheat: "Förvärmning vid billig el",
    preheatSub: "Värm extra inför dyra perioder",
    holiday: "Semesterläge",
    holidaySub: "Lägre måltemperatur",
    targetTemp: "Måltemperatur",
    summer: "Sommargräns",
    cancel: "Avbryt",
    holidayOnTitle: "Slå på semesterläge?",
    holidayOnBtn: "Slå på",
    holidayOffTitle: "Stänga av semesterläge?",
    holidayOffBtn: "Stäng av",
    holidayOnText: `Måltemperaturen sänks till ${HOLIDAY_TEMP}° och huset blir kallare.`,
    holidayOnManual: "Inga datum är satta, så semesterläget gäller tills du stänger av det.",
    holidayOffText: "PumpSteer går tillbaka till din vanliga måltemperatur och värmer upp huset igen.",
    holidayPeriod: "Semesterperiod",
    holidayClears: "Semesterdatumen rensas också, så att läget inte slås på igen automatiskt.",
    holidayUntilOff: "Tills jag stänger av",
    holidayWithDates: "Välj datum",
    holidayStart: "Start",
    holidayEnd: "Slut",
    holidaySave: "Spara",
    holidayFuture: "Semesterläget slås på automatiskt vid start och av vid slut. Du får en notis båda gångerna.",
    errEnd: "Slutet måste vara efter starten och i framtiden.",
    errMissing: "Fyll i både start och slut.",
    summerSub: "Ute över detta = ingen styrning",
    helpLabel: "Förklaring",
    help: {
      aggressiveness: (n) =>
        n === 0
          ? "Nivå 0 stänger av all prisstyrning. PumpSteer håller bara innetemperaturen mot målet med PI-reglering."
          : `Hur hårt PumpSteer får spara. På nivå ${n} bromsar den vid dyr el men släpper bromsen om inne går under målet −${COMFORT_DROP[n].toLocaleString("sv")}°. Vid förvärmning får inne bli högst +${PREHEAT_HEADROOM[n].toLocaleString("sv")}° över målet. Högre nivå = större besparing men större temperatursvängningar.`,
      target_temperature: () =>
        "Innetemperaturen PumpSteer styr mot. PI-regulatorn justerar signalen till värmepumpen så att inne hamnar här, och både bromsens komfortgräns och förvärmningens tak räknas från detta värde.",
      preheat: () =>
        "När en dyr period närmar sig och väderprognosen visar kyla värmer PumpSteer huset lite extra medan elen är billigare. Huset lagrar värmen och klarar sedan bromsen bättre. Stängs av automatiskt om inne redan når taket för vald aggressivitet.",
      holiday: () =>
        `Sänker måltemperaturen till ${HOLIDAY_TEMP}° under semesterperioden (start och slut ställs in med PumpSteers datum-entiteter). Prislogiken fungerar som vanligt.`,
      house_inertia: (v) => {
        const rin = Math.max(RAMP.min, Math.min(RAMP.max, (v ?? 2) * RAMP.scale));
        const rout = Math.max(RAMP.min, rin * RAMP.outFactor);
        return `Hur mjukt bromsen går in och ut. Värde × ${RAMP.scale} = minuter för inrampning (${RAMP.min}–${RAMP.max} min). Nu: in på ${Math.round(rin)} min, ut på ${Math.round(rout)} min. Bromsen börjar också rampa in så långt före en dyr period. Tyngre hus (betong, golvvärme) tål ett högre värde.`;
      },
      summer_threshold: () =>
        "När den riktiga utetemperaturen är på eller över gränsen går PumpSteer i sommarläge och skickar den riktiga utetemperaturen vidare oförändrad. Ingen bromsning eller förvärmning sker.",
    },
    ramp: "Brake Ramp Time",
    rampSub: "Hur mjukt bromsen går in",
    status: "Status",
    updated: "Uppdaterad",
    learning: "Termisk inlärning",
    notFound: "Hittar inga PumpSteer-entiteter. Är integrationen laddad?",
    loading: "Laddar…",
    now: "Nu",
    history: "Komfort och styrning",
    historySub: "Innetemperatur mot mål – bakgrunden visar när PumpSteer bromsade eller förvärmde, och vad som är planerat framåt",
    diag: "Diagnostik",
    diagSub: "Hur PI-regulatorn och bromsen har jobbat",
    copyDebug: "Kopiera felsökningsinfo",
    copied: "Kopierat ✓",
    dSignal: "Signalkedjan",
    dSignalSub: "Verklig ute → vad PI vill skicka → vad som skickas. Ytan mellan PI och skickat är prisstyrningen.",
    dPi: "PI-regulatorn",
    dPiSub: "I-termen fryses (randigt) medan bromsen är aktiv så att värmebehovet inte glöms bort. Streckat rött = integralclamp.",
    dBrake: "Bromsrampen",
    dBrakeSub: "brake_factor 0–1 och fasen under. Ramp in styrs av Brake Ramp Time.",
    dLog: "Händelselogg",
    dLogSub: "Senaste lägesbytena i perioden, nyast först",
    sPi: "PI vill skicka",
    sSent: "Skickat till pumpen",
    sBrakeArea: "Broms",
    sPreArea: "Förvärmning",
    sError: "Fel (mål − inne)",
    sP: "P-term",
    sI: "I-term",
    sFrozen: "I fryst",
    tError: "positivt = för kallt",
    tP: "reagerar direkt",
    tIof: "av clamp",
    tDemand: "P + I",
    tNoSafe: "ingen safe mode i perioden",
    tThermal: "ThermalModel",
    tSessions: "sessioner",
    tValidated: "validerade",
    phRampin: "Förbromsar", phBrake: "Bromsar", phHold: "Håller broms", phRampout: "Rampar ut", phPreheat: "Förvärmer", phSafe: "Säkert läge",
    evBrake: (p, p80) => `Pris ${p} > P80 ${p80}`,
    evPre: (m) => (m ? `Dyrt om ${m} min – rampar in` : "Dyrt snart – rampar in"),
    evHold: (m) => (m ? `Kort billig dipp – bromsen hålls (brygga ≤ ${m} min)` : "Kort billig dipp – bromsen hålls"),
    evRampout: "Priset tillbaka under P80 – släpper mjukt",
    evPreheat: (p, p30) => `Billigt (${p} < P30 ${p30})`,
    evNormal: "PI håller inne nära målet",
    evSafe: (c) => `Indata saknas – regulatorn ${c === "held" ? "hölls (held)" : c === "reset" ? "nollställdes (reset)" : "pausad"}`,
    noEvents: "Inga lägesbyten i perioden.",
    planned: "Planerat",
    plannedNote: "Till höger om nu: förväntad broms/förvärmning utifrån prisnivån, samma som prisplanen. Ungefärligt – styrningen kan börja bromsa lite tidigare och släpper bromsen om inne går under komfortgolvet.",
    noPrices: "Priser saknas än",
    plannedNone: "Inget planerat",
    braked: "Bromsade",
    preheated: "Förvärmde",
    lowestIndoor: "Lägsta inne",
    sIndoor: "Inne",
    sTarget: "Mål",
    sFake: "Till pumpen",
    sOutdoor: "Ute",
    noHist: "Ingen historik hittades för perioden.",
    modes: {
      normal: "Normal", braking: "Bromsar", pre_braking: "Förbromsar", brake_hold: "Håller broms",
      preheating: "Förvärmer", precool: "Förkyler", summer_mode: "Sommarläge", holiday: "Semester",
      safe_mode: "Säkert läge", error: "Fel",
    },
  },
  en: {
    title: "PumpSteer",
    toPump: "Sent to heat pump",
    realOut: "Real outdoor",
    indoor: "Indoor",
    target: "Target",
    priceNow: "Price now",
    outlook: "Weather outlook",
    nightMin: "Night min",
    next24: "Next 24 hours",
    cheap: "Cheap",
    normal: "Normal",
    expensive: "Expensive",
    plan: "Expected action",
    planBrake: "brake",
    planPreheat: "preheat possible",
    planNormal: "normal",
    noPlan: "No price plan yet – waiting for the next update.",
    why: "Why?",
    savings: "Estimated savings (beta)",
    savingsSub: "Estimate of the value of moving heat from expensive to cheap hours, versus today's mean price. Does not affect control.",
    savedIn: "Saved",
    perDay: "Average per day",
    total: "Total since start",
    shifted: "Braked energy",
    d7: "7 d",
    d30: "30 d",
    year: "Year",
    rangeName: { 7: "last 7 days", 30: "last 30 days", 365: "last year" },
    noStats: "No statistics yet. Home Assistant compiles them once per hour.",
    collecting: "Collecting data – bars fill in day by day. Savings only accrue while PumpSteer brakes or preheats.",
    estimateNote: "An estimate, not a measurement. Tune kWh per °C and hour in the integration options.",
    settings: "Settings",
    aggressiveness: "Aggressiveness",
    aggrNames: ["Off – comfort only", "Very gentle", "Gentle", "Balanced", "Saving", "Max saving"],
    preheat: "Preheat on cheap power",
    preheatSub: "Heat extra before expensive periods",
    holiday: "Holiday mode",
    holidaySub: "Lower target temperature",
    targetTemp: "Target temperature",
    summer: "Summer threshold",
    cancel: "Cancel",
    holidayOnTitle: "Turn on holiday mode?",
    holidayOnBtn: "Turn on",
    holidayOffTitle: "Turn off holiday mode?",
    holidayOffBtn: "Turn off",
    holidayOnText: `The target temperature drops to ${HOLIDAY_TEMP}° and the house gets colder.`,
    holidayOnManual: "No dates are set, so holiday mode stays on until you turn it off.",
    holidayOffText: "PumpSteer returns to your normal target temperature and heats the house up again.",
    holidayPeriod: "Holiday period",
    holidayClears: "The holiday dates are cleared too, so the mode does not turn itself back on.",
    holidayUntilOff: "Until I turn it off",
    holidayWithDates: "Choose dates",
    holidayStart: "Start",
    holidayEnd: "End",
    holidaySave: "Save",
    holidayFuture: "Holiday mode turns on automatically at the start and off at the end. You get a notification both times.",
    errEnd: "The end must be after the start and in the future.",
    errMissing: "Fill in both start and end.",
    summerSub: "Outdoor above this = no control",
    helpLabel: "Explanation",
    help: {
      aggressiveness: (n) =>
        n === 0
          ? "Level 0 turns off all price control. PumpSteer only holds the indoor temperature at target with PI control."
          : `How hard PumpSteer may save. At level ${n} it brakes on expensive power but releases the brake if indoor drops below target −${COMFORT_DROP[n]}°. When preheating, indoor may rise at most +${PREHEAT_HEADROOM[n]}° above target. Higher level = more saving but larger temperature swings.`,
      target_temperature: () =>
        "The indoor temperature PumpSteer steers towards. The PI controller adjusts the signal to the heat pump so indoor ends up here; the brake's comfort floor and the preheat ceiling are both counted from this value.",
      preheat: () =>
        "When an expensive period is approaching and the forecast is cold, PumpSteer heats the house a little extra while power is cheaper. The house stores the heat and handles the brake better. Stops automatically when indoor reaches the ceiling for the chosen aggressiveness.",
      holiday: () =>
        `Lowers the target to ${HOLIDAY_TEMP}° during the holiday period (start and end are set with PumpSteer's date entities). Price logic works as usual.`,
      house_inertia: (v) => {
        const rin = Math.max(RAMP.min, Math.min(RAMP.max, (v ?? 2) * RAMP.scale));
        const rout = Math.max(RAMP.min, rin * RAMP.outFactor);
        return `How softly the brake engages and releases. Value × ${RAMP.scale} = ramp-in minutes (${RAMP.min}–${RAMP.max} min). Now: in over ${Math.round(rin)} min, out over ${Math.round(rout)} min. The brake also starts ramping in this long before an expensive period. Heavier houses (concrete, underfloor heating) tolerate a higher value.`;
      },
      summer_threshold: () =>
        "When the real outdoor temperature is at or above this threshold, PumpSteer enters summer mode and passes the real outdoor temperature through unchanged. No braking or preheating.",
    },
    ramp: "Brake Ramp Time",
    rampSub: "How softly the brake engages",
    status: "Status",
    updated: "Updated",
    learning: "Thermal learning",
    notFound: "No PumpSteer entities found. Is the integration loaded?",
    loading: "Loading…",
    now: "Now",
    history: "Comfort and control",
    historySub: "Indoor vs target – the background shows when PumpSteer braked or preheated, and what is planned ahead",
    diag: "Diagnostics",
    diagSub: "How the PI controller and the brake have worked",
    copyDebug: "Copy debug info",
    copied: "Copied ✓",
    dSignal: "Signal chain",
    dSignalSub: "Real outdoor → what PI wants to send → what is sent. The area between PI and sent is the price control.",
    dPi: "PI controller",
    dPiSub: "The I term is frozen (striped) while the brake is active so heat demand is not forgotten. Dashed red = integral clamp.",
    dBrake: "Brake ramp",
    dBrakeSub: "brake_factor 0–1 with the phase below. Ramp-in is set by Brake Ramp Time.",
    dLog: "Event log",
    dLogSub: "Latest mode changes in the period, newest first",
    sPi: "PI wants to send",
    sSent: "Sent to pump",
    sBrakeArea: "Brake",
    sPreArea: "Preheat",
    sError: "Error (target − indoor)",
    sP: "P term",
    sI: "I term",
    sFrozen: "I frozen",
    tError: "positive = too cold",
    tP: "reacts immediately",
    tIof: "of clamp",
    tDemand: "P + I",
    tNoSafe: "no safe mode in the period",
    tThermal: "ThermalModel",
    tSessions: "sessions",
    tValidated: "validated",
    phRampin: "Pre-braking", phBrake: "Braking", phHold: "Holding brake", phRampout: "Ramping out", phPreheat: "Preheating", phSafe: "Safe mode",
    evBrake: (p, p80) => `Price ${p} > P80 ${p80}`,
    evPre: (m) => (m ? `Expensive in ${m} min – ramping in` : "Expensive soon – ramping in"),
    evHold: (m) => (m ? `Short cheap dip – brake held (bridge ≤ ${m} min)` : "Short cheap dip – brake held"),
    evRampout: "Price back below P80 – releasing softly",
    evPreheat: (p, p30) => `Cheap (${p} < P30 ${p30})`,
    evNormal: "PI holds indoor near target",
    evSafe: (c) => `Inputs missing – controller ${c === "held" ? "held" : c === "reset" ? "reset" : "paused"}`,
    noEvents: "No mode changes in the period.",
    planned: "Planned",
    plannedNote: "Right of now: expected brake/preheat from the price level, same as the price plan. Approximate – control may start braking slightly earlier and releases the brake if indoor drops below the comfort floor.",
    noPrices: "No prices yet",
    plannedNone: "Nothing planned",
    braked: "Braked",
    preheated: "Preheated",
    lowestIndoor: "Lowest indoor",
    sIndoor: "Indoor",
    sTarget: "Target",
    sFake: "Sent to pump",
    sOutdoor: "Outdoor",
    noHist: "No history found for this period.",
    modes: {
      normal: "Normal", braking: "Braking", pre_braking: "Pre-braking", brake_hold: "Holding brake",
      preheating: "Preheating", precool: "Precooling", summer_mode: "Summer mode", holiday: "Holiday",
      safe_mode: "Safe mode", error: "Error",
    },
  },
};

const CAT_COLOR = { cheap: "#4fa3ff", normal: "#8a929c", expensive: "#ff9f43" };
const MODE_COLOR = {
  braking: "#ff9f43", pre_braking: "#ff9f43", brake_hold: "#ff9f43", precool: "#ff9f43",
  preheating: "#4fa3ff", normal: "#3ecf8e", holiday: "#a78bfa",
  summer_mode: "#8a929c", safe_mode: "#ef5350", error: "#ef5350",
};
const SAVE_COLOR = "#3ecf8e";

const PHASE = { braking: "braked", pre_braking: "braked", brake_hold: "braked", preheating: "preheated" };
const PHASE_COLOR = { braked: "rgba(255, 159, 67, 0.22)", preheated: "rgba(79, 163, 255, 0.22)" };
// Mirrors PID_INTEGRAL_CLAMP in settings.py (display only).
const PI_CLAMP = 6;
const DPHASE_COLOR = { rampin: "#ffc58a", brake: "#ff9f43", hold: "#e07b1a", rampout: "#c98a4b", preheat: "#4fa3ff", safe: "#9aa3ad" };
const STRIPE = (rgb) => `repeating-linear-gradient(135deg, rgba(${rgb}, 0.3) 0 4px, transparent 4px 9px)`;
// Planned (not yet happened) phases: same hue, striped so they never read as history.
const PLAN_BG = {
  braked: "repeating-linear-gradient(135deg, rgba(255, 159, 67, 0.32) 0 5px, rgba(255, 159, 67, 0.08) 5px 10px)",
  preheated: "repeating-linear-gradient(135deg, rgba(79, 163, 255, 0.32) 0 5px, rgba(79, 163, 255, 0.08) 5px 10px)",
};

const toLocalInput = (d) => {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const num = (v) => {
  const n = typeof v === "number" ? v : parseFloat(v);
  return Number.isFinite(n) ? n : null;
};

class PumpSteerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._entries = null;
    this._entryIndex = 0;
    this._range = 30;
    this._stats = null;
    this._statsKey = null;
    this._statsLoading = false;
    this._lastSig = null;
    this._raf = null;
    this._histHours = 24;
    this._diagOpen = false;
    try {
      this._diagOpen = window.localStorage.getItem("pumpsteer.diagOpen") === "1";
    } catch (_e) {
      /* storage unavailable */
    }
    this._copied = false;
    this._helpOpen = new Set();
    this._confirm = null;
    this._onKey = (ev) => {
      if (ev.key === "Escape" && this._confirm) {
        this._confirm = null;
        this._scheduleRender();
      }
    };
    this._hist = null;
    this._histKey = null;
    this._histLoading = false;
    this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    this.shadowRoot.addEventListener("pointermove", (ev) => this._onHover(ev));
    this.shadowRoot.addEventListener("input", (ev) => this._onInput(ev));
    this.shadowRoot.addEventListener("change", (ev) => this._onInput(ev));
    this.addEventListener("pointerleave", () => this._onHover(null));
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._loadEntities();
    this._scheduleRender();
  }

  get hass() {
    return this._hass;
  }

  set narrow(v) {
    this._narrow = v;
    this._lastSig = null;
    this._scheduleRender();
  }

  set panel(v) {
    this._panel = v;
  }

  connectedCallback() {
    window.addEventListener("keydown", this._onKey);
    this._statsTimer = setInterval(() => {
      this._statsKey = null;
      this._histKey = null;
      this._scheduleRender();
    }, 5 * 60 * 1000);
  }

  disconnectedCallback() {
    window.removeEventListener("keydown", this._onKey);
    clearInterval(this._statsTimer);
  }

  get _t() {
    const lang = (this._hass?.language || "en").toLowerCase();
    return lang.startsWith("sv") ? TEXT.sv : TEXT.en;
  }

  get _lang() {
    return this._hass?.locale?.language || this._hass?.language || "en";
  }

  async _loadEntities() {
    try {
      this._entries = await this._hass.callWS({ type: "pumpsteer/entities" });
    } catch (err) {
      console.error("PumpSteer: could not load entities", err);
      this._entries = [];
    }
    this._lastSig = null;
    this._scheduleRender();
  }

  get _ids() {
    return this._entries?.[this._entryIndex]?.entities || {};
  }

  _state(key) {
    const id = this._ids[key];
    return id ? this._hass.states[id] : undefined;
  }

  _scheduleRender() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = null;
      this._render();
    });
  }

  _signature() {
    // Re-render only when one of our entities changed (hass updates are frequent).
    const parts = Object.values(this._ids).map((id) => this._hass.states[id]?.last_updated || "");
    return [parts.join("|"), this._range, this._entryIndex, this._statsKey, this._narrow, !!this._stats, this._histHours, this._histKey, this._diagOpen, this._copied, [...this._helpOpen].join(","), this._confirm ? this._confirm.key : ""].join("#");
  }

  async _loadStats() {
    const id = this._ids.savings;
    if (!id || this._statsLoading) return;
    const key = `${id}:${this._range}`;
    if (this._statsKey === key) return;
    this._statsLoading = true;
    const period = this._range === 365 ? "month" : "day";
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    if (this._range === 365) {
      start.setDate(1);
      start.setMonth(start.getMonth() - 11);
    } else {
      start.setDate(start.getDate() - (this._range - 1));
    }
    try {
      const res = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        statistic_ids: [id],
        period,
        types: ["change"],
      });
      this._stats = (res?.[id] || []).map((r) => ({
        start: typeof r.start === "number" ? new Date(r.start) : new Date(r.start),
        change: num(r.change) ?? 0,
      }));
    } catch (err) {
      console.error("PumpSteer: statistics failed", err);
      this._stats = [];
    }
    this._statsKey = key;
    this._statsLoading = false;
    this._lastSig = null;
    this._scheduleRender();
  }

  _fmt(v, digits = 1) {
    let n = num(v);
    if (n === null) return "–";
    if (Math.abs(n) < 0.5 * 10 ** -digits) n = 0; // avoid "−0,0"
    return n.toLocaleString(this._lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  _money(v, digits = 0) {
    const n = num(v);
    if (n === null) return "–";
    const cur = this._state("savings")?.attributes?.unit_of_measurement || "";
    return `${n.toLocaleString(this._lang, { minimumFractionDigits: digits, maximumFractionDigits: digits })} ${esc(cur)}`.trim();
  }

  _time(d) {
    // 24 h clock unless the user explicitly chose 12 h in their HA profile.
    const h12 = this._hass?.locale?.time_format === "12";
    return new Date(d).toLocaleTimeString(this._lang, { hour: "2-digit", minute: "2-digit", hour12: h12 });
  }

  async _onClick(ev) {
    const first = ev.composedPath()[0];
    if (first && first.tagName === "DIALOG" && this._confirm) {
      // Click on the backdrop (outside the dialog content) cancels.
      this._confirm = null;
      this._scheduleRender();
      return;
    }
    const el = ev.composedPath().find((n) => n.dataset && n.dataset.action);
    if (!el) return;
    const a = el.dataset.action;
    const hass = this._hass;
    try {
      if (a === "aggr") {
        await hass.callService("number", "set_value", { entity_id: this._ids.aggressiveness, value: Number(el.dataset.value) });
      } else if (a === "step") {
        const key = el.dataset.key;
        const st = this._state(key);
        const attrs = st?.attributes || {};
        const step = num(attrs.step) ?? 0.5;
        const cur = num(st?.state) ?? 0;
        let next = cur + step * Number(el.dataset.dir);
        if (num(attrs.min) !== null) next = Math.max(attrs.min, next);
        if (num(attrs.max) !== null) next = Math.min(attrs.max, next);
        await hass.callService("number", "set_value", { entity_id: this._ids[key], value: Math.round(next * 100) / 100 });
      } else if (a === "toggle") {
        const key = el.dataset.key;
        if (key === "holiday") {
          // Holiday mode changes comfort a lot: always ask first.
          const on = this._state(key)?.state !== "on";
          const dates = this._holidayDates();
          const start = new Date();
          start.setSeconds(0, 0);
          this._confirm = {
            key,
            on,
            useDates: !!dates,
            start: toLocalInput(dates ? dates.start : start),
            end: dates ? toLocalInput(dates.end) : "",
            error: "",
          };
          this._scheduleRender();
          return;
        }
        await hass.callService("switch", "toggle", { entity_id: this._ids[key] });
      } else if (a === "confirm-yes") {
        await this._confirmHoliday();
      } else if (a === "confirm-no") {
        this._confirm = null;
        this._scheduleRender();
      } else if (a === "range") {
        this._range = Number(el.dataset.value);
        this._stats = null;
        this._statsKey = null;
        this._scheduleRender();
      } else if (a === "help") {
        const k = el.dataset.key;
        if (this._helpOpen.has(k)) this._helpOpen.delete(k);
        else this._helpOpen.add(k);
        this._scheduleRender();
      } else if (a === "diag") {
        this._diagOpen = !this._diagOpen;
        try {
          window.localStorage.setItem("pumpsteer.diagOpen", this._diagOpen ? "1" : "0");
        } catch (_e) {
          /* storage unavailable */
        }
        this._scheduleRender();
      } else if (a === "copydebug") {
        await this._copyDebug();
      } else if (a === "hist") {
        this._histHours = Number(el.dataset.value);
        this._hist = null;
        this._histKey = null;
        this._scheduleRender();
      } else if (a === "entry") {
        this._entryIndex = Number(el.dataset.value);
        this._stats = null;
        this._statsKey = null;
        this._hist = null;
        this._histKey = null;
        this._lastSig = null;
        this._scheduleRender();
      }
    } catch (err) {
      console.error("PumpSteer: action failed", err);
    }
  }

  _explain(mode, a) {
    const t = this._t;
    const sv = t === TEXT.sv;
    const unit = esc((a.current_price_unit || "").split("/")[0]);
    const price = `${this._fmt(a.current_price, 2)} ${unit}`.trim();
    const off = this._fmt(Math.abs(num(a.price_offset_c) ?? 0), 1);
    const min = num(a.minutes_until_expensive);
    const minTxt = min !== null ? `${Math.round(min)} min` : "";
    switch (mode) {
      case "braking":
        return sv
          ? `Elpriset (${price}) ligger över dagens P80 (${this._fmt(a.p80, 2)}). PumpSteer höjer signalen till värmepumpen med ${off}° så att den drar ner. Bromsen släpper om inne går under ${this._fmt(a.comfort_floor_c)}°.`
          : `The price (${price}) is above today's P80 (${this._fmt(a.p80, 2)}). PumpSteer raises the signal to the heat pump by ${off}° so it backs off. The brake releases if indoor drops below ${this._fmt(a.comfort_floor_c)}°.`;
      case "pre_braking":
        return sv
          ? `En dyr period börjar om ${minTxt}. Bromsen rampas in i förväg så att den är på plats när priset stiger.`
          : `An expensive period starts in ${minTxt}. The brake ramps in early so it is in place when the price rises.`;
      case "brake_hold":
        return sv
          ? `Kort billigare paus mellan två dyra perioder – bromsen hålls kvar i stället för att släppa och ta i igen.`
          : `Short cheaper gap between two expensive periods – the brake is held instead of releasing and re-engaging.`;
      case "preheating":
        return sv
          ? `Dyr el om ${minTxt} och kallt väder väntas. Huset värms ${this._fmt(a.preheat_boost_c)}° extra medan elen är billigare.`
          : `Expensive power in ${minTxt} and cold weather ahead. The house is heated ${this._fmt(a.preheat_boost_c)}° extra while power is cheaper.`;
      case "precool":
        return sv
          ? `Varmt väder väntas. Signalen höjs för att undvika övervärmning.`
          : `Warm weather ahead. The signal is raised to avoid overheating.`;
      case "summer_mode":
        return sv
          ? `Ute är varmare än sommargränsen – den riktiga utetemperaturen skickas oförändrad.`
          : `Outdoor is above the summer threshold – the real outdoor temperature is passed through.`;
      case "holiday":
        return sv ? `Semesterläge: lägre måltemperatur, annars samma prislogik.` : `Holiday mode: lower target, otherwise the same price logic.`;
      case "safe_mode":
      case "error":
        return sv
          ? `Säkert läge – optimeringen är pausad. ${esc(a.status || "")}`
          : `Safe mode – optimisation paused. ${esc(a.status || "")}`;
      default: {
        if (num(a.aggressiveness) === 0) {
          return sv ? `Prisstyrning avstängd (aggressivitet 0). PumpSteer håller bara inomhustemperaturen.` : `Price control off (aggressiveness 0). PumpSteer only holds the indoor temperature.`;
        }
        if ((num(a.price_offset_c) ?? 0) > 0.05) {
          return sv ? `Bromsen rampas ut mjukt efter en dyr period.` : `The brake is ramping out softly after an expensive period.`;
        }
        return sv
          ? `Normal drift. PumpSteer håller inne nära målet (${this._fmt(a.target_temperature)}°). Priset är ${t[a.price_category] ? t[a.price_category].toLowerCase() : "normalt"} just nu.`
          : `Normal operation. PumpSteer holds indoor near the target (${this._fmt(a.target_temperature)}°). Price is ${t[a.price_category] ? t[a.price_category].toLowerCase() : "normal"} right now.`;
      }
    }
  }

  _priceChart(a, preheatOn) {
    const t = this._t;
    const plan = Array.isArray(a.price_plan) ? a.price_plan : [];
    if (!plan.length) return `<div class="muted">${t.noPlan}</div>`;
    const max = Math.max(...plan.map((p) => num(p.price) ?? 0), 0.0001);
    const min = Math.min(...plan.map((p) => num(p.price) ?? 0), 0);
    const span = max - Math.min(min, 0) || 1;
    const bars = plan
      .map((p, i) => {
        const v = num(p.price) ?? 0;
        const h = Math.max(3, Math.round(((v - Math.min(min, 0)) / span) * 100));
        const tip = `${this._time(p.start)} · ${this._fmt(v, 2)}`;
        return `<div class="bar${i === 0 ? " now" : ""}" title="${esc(tip)}" style="height:${h}%;background:${CAT_COLOR[p.category] || CAT_COLOR.normal};opacity:${i === 0 ? 1 : 0.6}"></div>`;
      })
      .join("");
    const planRow = plan
      .map((p) => {
        const c = p.category === "expensive" ? MODE_COLOR.braking : p.category === "cheap" && preheatOn ? MODE_COLOR.preheating : "var(--ps-track)";
        return `<div class="seg" style="background:${c}"></div>`;
      })
      .join("");
    const labels = plan
      .map((p) => {
        const d = new Date(p.start);
        const show = d.getMinutes() === 0 && d.getHours() % 3 === 0;
        return `<div class="lbl">${show ? String(d.getHours()).padStart(2, "0") : ""}</div>`;
      })
      .join("");
    const cols = `grid-template-columns:repeat(${plan.length},minmax(0,1fr))`;
    const t0 = new Date(plan[0].start).getTime();
    const slotMs = plan.length > 1 ? new Date(plan[1].start).getTime() - t0 : 3600000;
    const frac = Math.min(1, Math.max(0, (Date.now() - t0) / slotMs));
    const nowLeft = ((frac / plan.length) * 100).toFixed(3);
    return `
      <div class="chart-wrap">
        <div class="chart" style="${cols}">${bars}</div>
        <div class="nowline" style="left:${nowLeft}%"><span>${t.now} ${this._time(Date.now())}</span></div>
      </div>
      <div class="labels" style="${cols}">${labels}</div>
      <div class="small muted" style="margin:14px 0 6px">${t.plan}</div>
      <div class="planrow" style="${cols}">${planRow}</div>
      <div class="legend">
        <span><i style="background:${CAT_COLOR.cheap}"></i>${t.cheap}</span>
        <span><i style="background:${CAT_COLOR.normal}"></i>${t.normal}</span>
        <span><i style="background:${CAT_COLOR.expensive}"></i>${t.expensive}</span>
        <span class="sep"></span>
        <span><i style="background:${MODE_COLOR.braking}"></i>${t.planBrake}</span>
        <span><i style="background:${MODE_COLOR.preheating}"></i>${t.planPreheat}</span>
      </div>`;
  }

  _savingsSlots() {
    // One slot per day (or month) in the selected range, so a fresh install
    // shows a single thin bar at the right instead of one huge block.
    const year = this._range === 365;
    const key = (d) => (year ? `${d.getFullYear()}-${d.getMonth()}` : `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`);
    const byKey = new Map();
    (this._stats || []).forEach((r) => {
      const k = key(r.start);
      byKey.set(k, (byKey.get(k) ?? 0) + r.change);
    });
    const slots = [];
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    if (year) d.setDate(1);
    const n = year ? 12 : this._range;
    for (let i = n - 1; i >= 0; i--) {
      const s = new Date(d);
      if (year) s.setMonth(s.getMonth() - i);
      else s.setDate(s.getDate() - i);
      slots.push({ start: s, value: byKey.has(key(s)) ? byKey.get(key(s)) : null });
    }
    return slots;
  }

  _moneyAuto(v) {
    const n = Math.abs(num(v) ?? 0);
    return this._money(v, n < 10 ? 2 : n < 100 ? 1 : 0);
  }

  _savingsSection() {
    const t = this._t;
    const sav = this._state("savings");
    if (!sav) return "";
    const attrs = sav.attributes || {};
    const cur = esc(attrs.unit_of_measurement || "");
    const ranges = [7, 30, 365]
      .map((r) => `<button class="seg-btn ${r === this._range ? "on" : ""}" data-action="range" data-value="${r}">${r === 7 ? t.d7 : r === 30 ? t.d30 : t.year}</button>`)
      .join("");
    const tiles = (sum, perDay) => `
      <div class="tiles">
        <div class="tile"><div class="cap">${t.savedIn}, ${t.rangeName[this._range]}</div><div class="big" style="color:${SAVE_COLOR}">${sum}</div></div>
        <div class="tile"><div class="cap">${t.perDay}</div><div class="big">${perDay}</div></div>
        <div class="tile"><div class="cap">${t.total}</div><div class="big">${this._moneyAuto(sav.state)}</div></div>
        <div class="tile"><div class="cap">${t.shifted}</div><div class="big">${this._fmt(attrs.reduced_kwh, num(attrs.reduced_kwh) < 10 ? 1 : 0)} kWh</div></div>
      </div>`;
    let body;
    if (!this._stats) {
      body = `<div class="muted">${t.loading}</div>`;
    } else {
      const year = this._range === 365;
      const slots = this._savingsSlots();
      const have = slots.filter((s) => s.value !== null);
      const sum = have.reduce((a, s) => a + s.value, 0);
      const days = year ? Math.max(1, have.length * 30.4) : Math.max(1, have.length);
      // Fixed minimum scale so near-zero days stay near zero instead of filling the chart.
      const minScale = year ? 10 : 1;
      const hi = Math.max(minScale, ...have.map((s) => s.value));
      const lo = Math.min(0, ...have.map((s) => s.value));
      const span = hi - lo;
      const Y = (v) => ((hi - v) / span) * 100; // % from top
      const zero = Y(0);
      const bars = slots
        .map((s) => {
          const label = s.start.toLocaleDateString(this._lang, year ? { month: "long", year: "numeric" } : { weekday: "short", day: "numeric", month: "short" });
          if (s.value === null) return `<div class="sb empty" title="${esc(label)}"></div>`;
          const top = Math.min(Y(s.value), zero);
          const h = Math.max(0.8, Math.abs(Y(s.value) - zero));
          const color = s.value >= 0 ? SAVE_COLOR : "#ef5350";
          return `<div class="sb" title="${esc(label)} · ${this._moneyAuto(s.value)}"><div style="top:${top.toFixed(2)}%;height:${h.toFixed(2)}%;background:${color}"></div></div>`;
        })
        .join("");
      const grid = [hi, hi / 2, 0];
      if (lo < 0) grid.push(lo);
      const gridHtml = grid
        .map((g) => `<div class="gl${g === 0 ? " zero" : ""}" style="top:${Y(g).toFixed(2)}%"><span>${this._fmt(g, hi < 10 ? 1 : 0)}</span></div>`)
        .join("");
      const step = year ? 1 : this._range <= 7 ? 1 : 5;
      const labels = slots
        .map((s, i) => {
          const isLast = i === slots.length - 1;
          const show = year || this._range <= 7 || isLast || (slots.length - 1 - i) % step === 0;
          const txt = year
            ? s.start.toLocaleDateString(this._lang, { month: "narrow" })
            : this._range <= 7
              ? s.start.toLocaleDateString(this._lang, { weekday: "short" })
              : String(s.start.getDate());
          return `<div>${show ? esc(txt) : ""}</div>`;
        })
        .join("");
      const cols = `grid-template-columns:repeat(${slots.length},minmax(0,1fr))`;
      const collecting = have.length < 2 ? `<div class="small muted collecting">${t.collecting}</div>` : "";
      body = `
        ${tiles(this._moneyAuto(sum), this._moneyAuto(sum / days))}
        ${collecting}
        <div class="sv-chart">
          <div class="sv-axis-unit small muted">${cur}</div>
          <div class="lc" style="height:180px">
            ${gridHtml}
            <div class="sv-bars" style="${cols}">${bars}</div>
          </div>
          <div class="sv-labels" style="${cols}">${labels}</div>
        </div>`;
    }
    return `
      <section class="card">
        <div class="row-head">
          <div><h2>${t.savings}</h2><div class="small muted">${t.savingsSub}</div></div>
          <div class="segs">${ranges}</div>
        </div>
        ${body}
        <div class="small muted note">${t.estimateNote}</div>
      </section>`;
  }

  async _loadHistory() {
    const id = this._ids.control;
    if (!id || this._histLoading) return;
    const key = `${id}:${this._histHours}`;
    if (this._histKey === key) return;
    this._histLoading = true;
    const t1 = Date.now();
    // The window is centred on now: half history, half plan.
    const t0 = t1 - (this._histHours / 2) * 3600000;
    try {
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(t0).toISOString(),
        entity_ids: [id],
        minimal_response: false,
        no_attributes: false,
        significant_changes_only: false,
      });
      let lastA = {};
      let rows = (res?.[id] || [])
        .map((r) => {
          const a = r.a || lastA;
          lastA = a;
          const ts = r.lu ?? r.lc ?? r.last_updated;
          const t = typeof ts === "number" ? ts * 1000 : Date.parse(ts);
          return { t: Math.max(t, t0), s: num(r.s ?? r.state), a };
        })
        .filter((r) => Number.isFinite(r.t));
      // Keep the browser responsive: thin out dense data but keep every mode change.
      const maxRows = 1500;
      if (rows.length > maxRows) {
        const stride = Math.ceil(rows.length / maxRows);
        rows = rows.filter((r, i) => i % stride === 0 || i === rows.length - 1 || r.a.mode !== rows[i - 1]?.a.mode);
      }
      this._hist = { t0, t1, rows };
    } catch (err) {
      console.error("PumpSteer: history failed", err);
      this._hist = { t0, t1, rows: [] };
    }
    this._histKey = key;
    this._histLoading = false;
    this._lastSig = null;
    this._scheduleRender();
  }

  _ticks(t0, t1) {
    const hours = (t1 - t0) / 3600000;
    const step = hours <= 6 ? 1 : hours <= 24 ? 3 : 6;
    const out = [];
    const d = new Date(t0);
    d.setMinutes(0, 0, 0);
    d.setHours(d.getHours() + 1);
    for (; d.getTime() < t1; d.setHours(d.getHours() + 1)) {
      if (d.getHours() % step === 0) {
        out.push({ left: ((d.getTime() - t0) / (t1 - t0)) * 100, label: String(d.getHours()).padStart(2, "0") });
      }
    }
    return out;
  }

  _lineChart(series, { t0, t1, height = 150, fixed = null, unit = "", digits = 1, bands = "", areas = [], legendExtra = "" }) {
    const vals = series.flatMap((s) => s.points.map((p) => p[1]).filter((v) => v !== null));
    if (!vals.length) return "";
    let lo = fixed ? fixed[0] : Math.min(...vals);
    let hi = fixed ? fixed[1] : Math.max(...vals);
    if (!fixed) {
      const pad = (hi - lo) * 0.08 || 0.5;
      lo -= pad;
      hi += pad;
    }
    const X = (t) => (((t - t0) / (t1 - t0)) * 1000).toFixed(1);
    const Y = (v) => (100 - ((v - lo) / (hi - lo)) * 100).toFixed(2);
    const paths = series
      .map((s) => {
        let d = "";
        let open = false;
        s.points.forEach(([t, v]) => {
          if (v === null) {
            open = false;
            return;
          }
          d += open ? ` H${X(t)} V${Y(v)}` : ` M${X(t)} ${Y(v)}`;
          open = true;
        });
        if (open) d += ` H${s.end != null ? X(Math.min(s.end, t1)) : 1000}`;
        return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.width || 2}" ${s.dash ? 'stroke-dasharray="6 4"' : ""} vector-effect="non-scaling-stroke"></path>`;
      })
      .join("");
    const step = (pts) => {
      const out = [];
      pts.forEach(([t, v], i) => {
        if (i) out.push([t, pts[i - 1][1]]);
        out.push([t, v]);
      });
      return out;
    };
    const areaHtml = areas
      .map((ar) => {
        const top = step(ar.top.filter((p) => p[1] !== null));
        const base = step(ar.base.filter((p) => p[1] !== null)).reverse();
        if (!top.length || !base.length) return "";
        const pts = [...top, ...base].map(([t, v]) => `${X(t)} ${Y(v)}`).join(" L");
        return `<path d="M${pts} Z" fill="${ar.fill}" stroke="none"></path>`;
      })
      .join("");
    const grid = [hi, (hi + lo) / 2, lo];
    if (lo < 0 && hi > 0) {
      const near = (g) => Math.abs(g) / (hi - lo) < 0.12;
      for (let k = grid.length - 1; k >= 0; k--) if (near(grid[k])) grid.splice(k, 1);
      grid.push(0);
    }
    const gridHtml = grid
      .map((g) => `<div class="gl${g === 0 ? " zero" : ""}" style="top:${Y(g)}%"><span>${this._fmt(g, digits)}${unit}</span></div>`)
      .join("");
    const legend = series.filter((s) => !s.noLegend).map((s) => `<span><i class="${s.dash ? "dash" : ""}" style="${s.dash ? `border-color:${s.color}` : `background:${s.color}`}"></i>${s.name}</span>`).join("");
    return `
      <div class="lc" style="height:${height}px">
        ${bands}
        ${gridHtml}
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${areaHtml}${paths}</svg>
      </div>
      <div class="legend compact">${legend}${legendExtra}</div>`;
  }

  _planSlots() {
    const a = this._state("control")?.attributes || {};
    const plan = Array.isArray(a.price_plan) ? a.price_plan : [];
    const preheatOn = this._state("preheat")?.state === "on";
    const starts = plan.map((p) => new Date(p.start).getTime());
    const slotMs = starts.length > 1 ? starts[1] - starts[0] : 3600000;
    return plan
      .map((p, i) => ({
        start: starts[i],
        end: i + 1 < starts.length ? starts[i + 1] : starts[i] + slotMs,
        price: num(p.price),
        cat: p.category,
        g: p.category === "expensive" ? "braked" : p.category === "cheap" && preheatOn ? "preheated" : null,
      }))
      .filter((p) => Number.isFinite(p.start));
  }

  _futureTarget(from, to) {
    // Target ahead: the number entity, or HOLIDAY_TEMP while holiday applies.
    const base = num(this._state("target_temperature")?.state) ?? num(this._state("control")?.attributes?.target_temperature);
    if (base === null) return [];
    const hol = this._holidayDates();
    const manualHoliday = this._state("holiday")?.state === "on" && !hol;
    const at = (x) => (manualHoliday || (hol && x >= hol.start.getTime() && x < hol.end.getTime()) ? HOLIDAY_TEMP : base);
    const pts = [[from, at(from)]];
    if (hol) {
      [hol.start.getTime(), hol.end.getTime()].filter((x) => x > from && x < to).forEach((x) => pts.push([x, at(x)]));
    }
    return pts;
  }

  _historySection() {
    const t = this._t;
    const hh = [24, 48]
      .map((h) => `<button class="seg-btn ${h === this._histHours ? "on" : ""}" data-action="hist" data-value="${h}">${h} h</button>`)
      .join("");
    const h = this._hist;
    let body;
    if (!h) {
      body = `<div class="muted">${t.loading}</div>`;
    } else if (!h.rows.length) {
      body = `<div class="muted">${t.noHist}</div>`;
    } else {
      const R = h.rows;
      const now = Date.now();
      const half = (this._histHours / 2) * 3600000;
      const v0 = now - half;
      const v1 = now + half;
      const span = v1 - v0;
      const pct = (x) => (((Math.min(v1, Math.max(v0, x)) - v0) / span) * 100).toFixed(3);
      const band = (start, end, bg, cls, label) =>
        end > start ? `<div class="phase${cls}" style="left:${pct(start)}%;width:${(pct(end) - pct(start)).toFixed(3)}%;background:${bg}" title="${esc(label)}"></div>` : "";
      // Group consecutive rows into control phases (braking, preheating, ...).
      const runs = [];
      R.forEach((r) => {
        const g = PHASE[r.a.mode] || null;
        const last = runs[runs.length - 1];
        if (last && last.g === g) return;
        if (last) last.end = r.t;
        runs.push({ g, start: r.t, end: h.t1 });
      });
      const hours = (g) => runs.filter((r) => r.g === g).reduce((acc, r) => acc + (r.end - r.start), 0) / 3600000;
      const past = runs
        .filter((r) => r.g)
        .map((r) => band(r.start, r.end, PHASE_COLOR[r.g], "", `${t[r.g]} ${this._time(r.start)}–${this._time(r.end)}`))
        .join("");
      // Planned phases: same simple rule as the price plan (expensive = brake,
      // cheap = preheat when the preheat switch is on). Display only.
      const plan = this._planSlots();
      const futureRuns = [];
      plan.forEach((p) => {
        const g = p.g;
        const last = futureRuns[futureRuns.length - 1];
        if (last && last.g === g && last.end === p.start) {
          last.end = p.end;
          return;
        }
        futureRuns.push({ g, start: p.start, end: p.end });
      });
      const planEnd = plan.length ? plan[plan.length - 1].end : now;
      const future =
        futureRuns
          .filter((r) => r.g && r.end > now)
          .map((r) => band(Math.max(r.start, now), r.end, PLAN_BG[r.g], " plan", `${t.planned}: ${t[r.g]} ${this._time(r.start)}–${this._time(r.end)}`))
          .join("") +
        (planEnd < v1 ? `<div class="phase nodata" style="left:${pct(planEnd)}%;width:${(100 - pct(planEnd)).toFixed(3)}%"><span>${t.noPrices}</span></div>` : "");
      const nowLine = `<div class="nowline" style="left:${pct(now)}%"><span>${t.now} ${this._time(now)}</span></div>`;
      const indoorVals = R.map((r) => num(r.a.indoor_temperature)).filter((v) => v !== null);
      const minIn = indoorVals.length ? Math.min(...indoorVals) : null;
      const chart = this._lineChart(
        [
          { name: t.sIndoor, color: "var(--primary-text-color)", points: R.map((r) => [r.t, num(r.a.indoor_temperature)]), width: 2.5, end: h.t1 },
          { name: t.sTarget, color: "#3ecf8e", points: [...R.map((r) => [r.t, num(r.a.target_temperature)]), ...this._futureTarget(h.t1, v1)], dash: true },
        ],
        { t0: v0, t1: v1, height: 220, unit: "°", bands: past + future + nowLine }
      );
      this._view = { v0, v1, now, plan };
      const ticks = this._ticks(v0, v1)
        .map((k) => `<span style="left:${k.left.toFixed(2)}%">${k.label}</span>`)
        .join("");
      body = `
        <div class="hist-sum">
          <div><span class="dot" style="background:${MODE_COLOR.braking}"></span>${t.braked} <b>${this._fmt(hours("braked"), 1)} h</b></div>
          <div><span class="dot" style="background:${MODE_COLOR.preheating}"></span>${t.preheated} <b>${this._fmt(hours("preheated"), 1)} h</b></div>
          <div>${t.lowestIndoor} <b>${this._fmt(minIn)}°</b></div>
        </div>
        <div class="hov" data-kind="comfort" data-t0="${v0}" data-t1="${v1}">
          ${chart.replace('<div class="legend compact">', `<div class="ticks">${ticks}</div><div class="legend compact">`).replace(/<\/div>\s*$/, `<span><i class="plan-key"></i>${t.planned}</span></div>`)}
          <div class="cursor" hidden></div>
          <div class="readout" hidden></div>
        </div>
        <div class="small muted" style="margin-top:8px">${t.plannedNote}</div>`;
    }
    return `
      <section class="card">
        <div class="row-head">
          <div><h2>${t.history}</h2><div class="small muted">${t.historySub}</div></div>
          <div class="segs">${hh}</div>
        </div>
        ${body}
      </section>`;
  }

  _onHover(ev) {
    const all = [...this.shadowRoot.querySelectorAll(".hov")];
    if (!all.length) return;
    const box = ev && ev.composedPath().find((n) => n.classList && n.classList.contains("hov"));
    if (!box || !this._hist?.rows.length) {
      all.forEach((h) => this._placeCursor(h, null, false));
      return;
    }
    const AXIS = 40; // px reserved for the y-axis labels
    const rect = box.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (ev.clientX - rect.left - AXIS) / Math.max(1, rect.width - AXIS)));
    const t0 = Number(box.dataset.t0);
    const t1 = Number(box.dataset.t1);
    const tt = t0 + f * (t1 - t0);
    // One time cursor across all charts; the readout only in the chart under the pointer.
    all.forEach((h) => this._placeCursor(h, tt, h === box));
  }

  _placeCursor(h, tt, active) {
    const cur = h.querySelector(".cursor");
    const out = h.querySelector(".readout");
    if (!cur || !out) return;
    const t0 = Number(h.dataset.t0);
    const t1 = Number(h.dataset.t1);
    if (tt === null || !(tt >= t0 && tt <= t1)) {
      cur.hidden = true;
      out.hidden = true;
      return;
    }
    const AXIS = 40;
    const rect = h.getBoundingClientRect();
    const f = (tt - t0) / (t1 - t0);
    const x = AXIS + f * (rect.width - AXIS);
    const lc = h.querySelector(".lc");
    if (lc) {
      // Cursor spans the plot area only, whatever sits below it.
      cur.style.top = `${lc.offsetTop}px`;
      cur.style.height = `${lc.offsetHeight}px`;
      cur.style.bottom = "auto";
    }
    cur.hidden = false;
    cur.style.left = `${x.toFixed(1)}px`;
    const html = active ? this._readout(h.dataset.kind, tt) : "";
    out.hidden = !html;
    if (!html) return;
    out.style.left = f > 0.55 ? "auto" : `${(x + 10).toFixed(1)}px`;
    out.style.right = f > 0.55 ? `${(rect.width - x + 10).toFixed(1)}px` : "auto";
    out.innerHTML = html;
  }

  _rowAt(tt) {
    const rows = this._hist?.rows || [];
    if (!rows.length) return null;
    let lo = 0;
    let hi = rows.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (rows[mid].t <= tt) lo = mid;
      else hi = mid - 1;
    }
    return rows[lo];
  }

  _readout(kind, tt) {
    const t = this._t;
    const view = this._view || { now: this._hist?.t1 ?? Date.now(), plan: [] };
    if (kind === "comfort" && tt > view.now) {
      const slot = view.plan.find((p) => tt >= p.start && tt < p.end);
      const tgt = this._futureTarget(tt, tt + 1)[0];
      return slot
        ? `<b>${this._time(tt)} · ${t.planned}</b>
      <div>${slot.g ? t[slot.g] : t.plannedNone}</div>
      <div>${t.priceNow} ${this._fmt(slot.price, 2)} · ${esc(t[slot.cat] || slot.cat || "")}</div>
      ${tgt ? `<div>${t.sTarget} ${this._fmt(tgt[1])}°</div>` : ""}`
        : `<b>${this._time(tt)}</b><div>${t.noPrices}</div>`;
    }
    const r = this._rowAt(tt);
    if (!r) return "";
    const a = r.a;
    const head = `<b>${this._time(tt)} · ${esc(t.modes[a.mode] || a.mode || "")}</b>`;
    if (kind === "signal") {
      const off = num(a.price_offset_c) ?? 0;
      return `${head}
      <div>${t.sOutdoor} ${this._fmt(a.outdoor_temperature)}° · PI ${this._fmt(r.s === null ? null : r.s - off)}°</div>
      <div>${t.sSent} ${this._fmt(r.s)}° (${off >= 0 ? "+" : ""}${this._fmt(off)}°)</div>`;
    }
    if (kind === "pi") {
      const i = num(a.pi_i_term);
      return `${head}
      <div>${t.sError} ${this._fmt(a.pi_error_c, 2)}°</div>
      <div>P ${this._fmt(a.pi_p_term, 2)} · I ${this._fmt(i, 2)}${(num(a.brake_factor) ?? 0) > 0 ? ` (${t.sFrozen.toLowerCase()})` : ""}${i === null ? "" : ` · ${Math.round((Math.abs(i) / PI_CLAMP) * 100)} % ${t.tIof}`}</div>`;
    }
    if (kind === "brake") {
      const ph = this._phaseOf(a);
      return `${head}
      <div>brake_factor ${this._fmt(a.brake_factor, 2)}${ph ? ` · ${this._phaseName(ph)}` : ""}</div>`;
    }
    return `${head}
      <div>${t.sIndoor} ${this._fmt(a.indoor_temperature)}° · ${t.sTarget} ${this._fmt(a.target_temperature)}°</div>
      <div>${t.sFake} ${this._fmt(r.s)}° · ${t.sOutdoor} ${this._fmt(a.outdoor_temperature)}°</div>
      <div>${t.priceNow} ${this._fmt(a.current_price, 2)}</div>`;
  }

  _phaseOf(a) {
    const bf = num(a.brake_factor) ?? 0;
    switch (a.mode) {
      case "pre_braking":
        return "rampin";
      case "braking":
        return "brake";
      case "brake_hold":
        return "hold";
      case "preheating":
        return "preheat";
      case "safe_mode":
        return "safe";
      default:
        return bf > 0.001 ? "rampout" : null;
    }
  }

  _phaseName(ph) {
    const t = this._t;
    return { rampin: t.phRampin, brake: t.phBrake, hold: t.phHold, rampout: t.phRampout, preheat: t.phPreheat, safe: t.phSafe }[ph] || "";
  }

  _diagSection() {
    const t = this._t;
    const head = `
      <div class="row-head" style="margin-bottom:0">
        <button class="diag-toggle" data-action="diag" aria-expanded="${this._diagOpen}">
          <span class="chev">${this._diagOpen ? "▾" : "▸"}</span>
          <span><span class="diag-title">${t.diag}</span><span class="small muted">${t.diagSub}</span></span>
        </button>
        <button class="seg-btn diag-copy" data-action="copydebug">${this._copied ? t.copied : t.copyDebug}</button>
      </div>`;
    if (!this._diagOpen) return `<section class="card">${head}</section>`;
    const h = this._hist;
    if (!h) return `<section class="card">${head}<div class="muted" style="margin-top:12px">${t.loading}</div></section>`;
    if (!h.rows.length) return `<section class="card">${head}<div class="muted" style="margin-top:12px">${t.noHist}</div></section>`;

    const R = h.rows;
    const d0 = h.t0;
    const d1 = h.t1;
    const span = d1 - d0;
    const a = this._state("control")?.attributes || {};
    const pct = (x) => (((Math.min(d1, Math.max(d0, x)) - d0) / span) * 100).toFixed(3);
    const runs = (key) => {
      const out = [];
      R.forEach((r) => {
        const g = key(r);
        const last = out[out.length - 1];
        if (last && last.g === g) return;
        if (last) last.end = r.t;
        out.push({ g, start: r.t, end: d1, r });
      });
      return out;
    };
    const ticks = this._ticks(d0, d1)
      .map((k) => `<span style="left:${k.left.toFixed(2)}%">${k.label}</span>`)
      .join("");
    const sw = (bg) => `<span><i style="background:${bg}"></i>`;
    const wrap = (kind, title, sub, chart, extra = "") => `
      <div class="diag-block">
        <h3>${title}</h3>
        <div class="small muted">${sub}</div>
        <div class="hov" data-kind="${kind}" data-t0="${d0}" data-t1="${d1}">
          ${chart.replace('<div class="legend compact">', `${extra}<div class="ticks">${ticks}</div><div class="legend compact">`)}
          <div class="cursor" hidden></div>
          <div class="readout" hidden></div>
        </div>
      </div>`;

    // 1. Signal chain: outdoor, PI signal (sent − price offset), sent.
    const piPts = R.map((r) => [r.t, r.s === null ? null : r.s - (num(r.a.price_offset_c) ?? 0)]);
    const sentPts = R.map((r) => [r.t, r.s]);
    const signal = this._lineChart(
      [
        { name: t.sOutdoor, color: "#8a94a3", points: R.map((r) => [r.t, num(r.a.outdoor_temperature)]), width: 1.5, end: d1 },
        { name: t.sPi, color: "#b48cff", points: piPts, dash: true, end: d1 },
        { name: t.sSent, color: "var(--primary-text-color)", points: sentPts, width: 2.2, end: d1 },
      ],
      {
        t0: d0,
        t1: d1,
        height: 200,
        unit: "°",
        digits: 0,
        areas: [
          { fill: "rgba(255, 159, 67, 0.35)", top: R.map((r, i) => [r.t, sentPts[i][1] === null || piPts[i][1] === null ? null : Math.max(sentPts[i][1], piPts[i][1])]), base: piPts },
          { fill: "rgba(79, 163, 255, 0.4)", top: R.map((r, i) => [r.t, sentPts[i][1] === null || piPts[i][1] === null ? null : Math.min(sentPts[i][1], piPts[i][1])]), base: piPts },
        ],
        legendExtra: `${sw("rgba(255, 159, 67, 0.5)")}${t.sBrakeArea}</span>${sw("rgba(79, 163, 255, 0.5)")}${t.sPreArea}</span>`,
      }
    );

    // 2. PI terms. The integral is frozen whenever brake_factor > 0.
    const frozen = runs((r) => (num(r.a.brake_factor) ?? 0) > 0)
      .filter((r) => r.g)
      .map((r) => `<div class="phase" style="left:${pct(r.start)}%;width:${(pct(r.end) - pct(r.start)).toFixed(3)}%;background:${STRIPE("180, 140, 255")}" title="${esc(`${t.sFrozen} ${this._time(r.start)}–${this._time(r.end)}`)}"></div>`)
      .join("");
    const piVals = R.flatMap((r) => [num(r.a.pi_error_c), num(r.a.pi_p_term), num(r.a.pi_i_term)]).filter((v) => v !== null);
    const piMax = Math.max(PI_CLAMP, ...piVals.map(Math.abs)) * 1.1;
    const pi = this._lineChart(
      [
        { name: "+clamp", color: "#ff6b6b", points: [[d0, PI_CLAMP]], dash: true, width: 1, noLegend: true },
        { name: "−clamp", color: "#ff6b6b", points: [[d0, -PI_CLAMP]], dash: true, width: 1, noLegend: true },
        { name: t.sP, color: "#4dd0e1", points: R.map((r) => [r.t, num(r.a.pi_p_term)]), width: 1.8, end: d1 },
        { name: t.sError, color: "var(--primary-text-color)", points: R.map((r) => [r.t, num(r.a.pi_error_c)]), width: 2, end: d1 },
      ],
      {
        t0: d0,
        t1: d1,
        height: 180,
        fixed: [-piMax, piMax],
        digits: 1,
        bands: frozen,
        areas: [{ fill: "rgba(180, 140, 255, 0.35)", top: R.map((r) => [r.t, num(r.a.pi_i_term)]), base: R.map((r) => [r.t, 0]) }],
        legendExtra: `${sw("rgba(180, 140, 255, 0.5)")}${t.sI}</span>${sw(STRIPE("180, 140, 255"))}${t.sFrozen}</span>`,
      }
    );

    // 3. Brake ramp with a phase strip.
    const phaseRuns = runs((r) => this._phaseOf(r.a)).filter((r) => r.g);
    const strip = `<div class="pstrip">${phaseRuns
      .map((r) => `<div style="left:${pct(r.start)}%;width:${Math.max(0.2, pct(r.end) - pct(r.start)).toFixed(3)}%;background:${DPHASE_COLOR[r.g]}" title="${esc(`${this._phaseName(r.g)} ${this._time(r.start)}–${this._time(r.end)}`)}"></div>`)
      .join("")}</div>`;
    const bfPts = R.map((r) => [r.t, num(r.a.brake_factor) ?? 0]);
    const brake = this._lineChart([{ name: "brake_factor", color: MODE_COLOR.braking, points: bfPts, width: 2, end: d1 }], {
      t0: d0,
      t1: d1,
      height: 110,
      fixed: [-0.05, 1.08],
      digits: 1,
      areas: [{ fill: "rgba(255, 159, 67, 0.3)", top: bfPts, base: R.map((r) => [r.t, 0]) }],
      legendExtra: ["rampin", "brake", "hold", "rampout", "preheat", "safe"].map((k) => `${sw(DPHASE_COLOR[k])}${this._phaseName(k)}</span>`).join(""),
    });

    // Tiles from the current state.
    const iNow = num(a.pi_i_term);
    const ipct = iNow === null ? null : Math.min(100, Math.round((Math.abs(iNow) / PI_CLAMP) * 100));
    const safeRows = R.filter((r) => r.a.mode === "safe_mode");
    const lastSafe = safeRows[safeRows.length - 1];
    const bar = (w, c) => `<div class="mbar"><div style="width:${w}%;background:${c}"></div></div>`;
    const tile = (cap, val, sub, extra = "") => `<div class="dtile"><div class="cap">${cap}</div><div class="dval">${val}</div><div class="small muted">${sub}</div>${extra}</div>`;
    const phNow = this._phaseOf(a);
    const tiles = [
      tile(t.sError, `${this._fmt(a.pi_error_c, 2)}°`, t.tError),
      tile(t.sP, this._fmt(a.pi_p_term, 2), t.tP),
      tile(t.sI, this._fmt(iNow, 2), ipct === null ? "–" : `${ipct} % ${t.tIof} ±${PI_CLAMP}`, ipct === null ? "" : bar(ipct, ipct > 80 ? "#ff6b6b" : "#b48cff")),
      tile("Heating demand", `${this._fmt(a.heating_demand_c, 2)}°`, t.tDemand),
      tile("Brake factor", this._fmt(a.brake_factor, 2), phNow ? this._phaseName(phNow) : esc(t.modes[a.mode] || a.mode || "")),
      tile("controller_state", lastSafe ? esc(lastSafe.a.controller_state || "–") : "–", lastSafe ? `${t.phSafe} ${this._time(lastSafe.t)}` : t.tNoSafe),
      tile(
        t.tThermal,
        `${this._fmt(a.thermal_confidence_percent, 0)} %`,
        `${this._fmt(a.thermal_learning_sessions, 0)} ${t.tSessions} · ${this._fmt(a.thermal_validated_sessions, 0)} ${t.tValidated}${num(a.thermal_prediction_mae_c) !== null ? ` · MAE ${this._fmt(a.thermal_prediction_mae_c, 2)}°` : ""}`,
        bar(Math.min(100, num(a.thermal_confidence_percent) ?? 0), "#3ecf8e")
      ),
    ].join("");

    // Event log: mode changes (ramp-out split from normal), newest first.
    const evKey = (r) => `${r.a.mode}|${this._phaseOf(r.a) === "rampout" ? "out" : ""}`;
    const detail = (r) => {
      const x = r.a;
      switch (x.mode) {
        case "braking":
          return t.evBrake(this._fmt(x.current_price, 2), this._fmt(x.p80, 2));
        case "pre_braking":
          return t.evPre(num(x.minutes_until_expensive) !== null ? Math.round(num(x.minutes_until_expensive)) : null);
        case "brake_hold":
          return t.evHold(num(x.bridge_limit_minutes) !== null ? Math.round(num(x.bridge_limit_minutes)) : null);
        case "preheating":
          return t.evPreheat(this._fmt(x.current_price, 2), this._fmt(x.p30, 2));
        case "safe_mode":
          return t.evSafe(x.controller_state);
        case "normal":
          return this._phaseOf(x) === "rampout" ? t.evRampout : t.evNormal;
        default:
          return "";
      }
    };
    const events = runs(evKey)
      .slice(1) // the first run started before the period
      .reverse()
      .slice(0, 15)
      .map((ev) => {
        const ph = this._phaseOf(ev.r.a);
        const color = ph ? DPHASE_COLOR[ph] : "#3ecf8e";
        const name = ph === "rampout" ? t.phRampout : t.modes[ev.r.a.mode] || ev.r.a.mode || "";
        return `<div class="ev"><span class="evt">${this._time(ev.start)}</span><span class="dot" style="background:${color}"></span><b>${esc(name)}</b><span class="muted">${esc(detail(ev.r))}</span></div>`;
      })
      .join("");

    return `
      <section class="card">
        ${head}
        <div class="diag-body">
          <div class="dtiles">${tiles}</div>
          ${wrap("signal", t.dSignal, t.dSignalSub, signal)}
          ${wrap("pi", t.dPi, t.dPiSub, pi)}
          ${wrap("brake", t.dBrake, t.dBrakeSub, brake, strip)}
          <div class="diag-block">
            <h3>${t.dLog}</h3>
            <div class="small muted">${t.dLogSub}</div>
            <div class="evlog">${events || `<div class="muted" style="padding:8px 0">${t.noEvents}</div>`}</div>
          </div>
        </div>
      </section>`;
  }

  async _copyDebug() {
    const a = { ...(this._state("control")?.attributes || {}) };
    delete a.price_plan;
    const st = (k) => this._state(k)?.state ?? null;
    const info = {
      captured: new Date().toISOString(),
      state: this._state("control")?.state ?? null,
      settings: {
        target_temperature: st("target_temperature"),
        aggressiveness: st("aggressiveness"),
        house_inertia: st("house_inertia"),
        summer_threshold: st("summer_threshold"),
        preheat: st("preheat"),
        holiday: st("holiday"),
      },
      attributes: a,
    };
    const text = JSON.stringify(info, null, 2);
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch (_e) {
      // Fallback for non-secure (http) origins where the clipboard API is missing.
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      this.shadowRoot.appendChild(ta);
      ta.select();
      try {
        ok = document.execCommand("copy");
      } catch (_e2) {
        ok = false;
      }
      ta.remove();
    }
    if (!ok) return;
    this._copied = true;
    this._scheduleRender();
    setTimeout(() => {
      this._copied = false;
      this._scheduleRender();
    }, 2000);
  }

  _holidayDates() {
    const dt = (key) => {
      const st = this._state(key);
      const d = st && !["unknown", "unavailable", ""].includes(st.state) ? new Date(st.state) : null;
      return d && !Number.isNaN(d.getTime()) && d.getFullYear() > 1970 ? d : null;
    };
    const start = dt("holiday_start");
    const end = dt("holiday_end");
    return start && end && end > start ? { start, end } : null;
  }

  _onInput(ev) {
    const el = ev.composedPath()[0];
    const field = el?.dataset?.field;
    if (!field || !this._confirm) return;
    if (field === "mode") {
      this._confirm.useDates = el.value === "dates";
      this._confirm.error = "";
      this._refreshDialog();
    } else {
      this._confirm[field] = el.value;
      if (this._confirm.error) {
        this._confirm.error = "";
        this.shadowRoot.querySelector(".modal .err")?.remove();
      }
    }
  }

  _refreshDialog() {
    const old = this.shadowRoot.querySelector("dialog.modal");
    if (old) old.remove();
    if (!this._confirm) return;
    this.shadowRoot.querySelector(".page")?.insertAdjacentHTML("beforeend", this._confirmDialog());
    const dlg = this.shadowRoot.querySelector("dialog.modal");
    if (!dlg) return;
    try {
      dlg.showModal(); // top layer: always centred in the viewport
    } catch (_e) {
      dlg.setAttribute("open", "");
    }
    // Native Escape closes the dialog; keep our state in step.
    dlg.addEventListener("cancel", () => {
      this._confirm = null;
      this._scheduleRender();
    });
  }

  async _confirmHoliday() {
    const c = this._confirm;
    if (!c) return;
    const hass = this._hass;
    const ids = this._ids;
    const setDt = (key, iso) => (ids[key] ? hass.callService("datetime", "set_value", { entity_id: ids[key], datetime: iso }) : null);
    const CLEARED = "1970-01-01T00:00:00+00:00"; // holiday.py treats 1970 as "no date"

    if (!c.on) {
      this._confirm = null;
      this._scheduleRender();
      await hass.callService("switch", "turn_off", { entity_id: ids.holiday });
      if (this._holidayDates()) await Promise.all([setDt("holiday_start", CLEARED), setDt("holiday_end", CLEARED)]);
      return;
    }

    if (!c.useDates) {
      this._confirm = null;
      this._scheduleRender();
      if (this._holidayDates()) await Promise.all([setDt("holiday_start", CLEARED), setDt("holiday_end", CLEARED)]);
      await hass.callService("switch", "turn_on", { entity_id: ids.holiday });
      return;
    }

    const start = c.start ? new Date(c.start) : null;
    const end = c.end ? new Date(c.end) : null;
    if (!start || !end || Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
      c.error = this._t.errMissing;
      this._refreshDialog();
      return;
    }
    if (end <= start || end.getTime() <= Date.now()) {
      c.error = this._t.errEnd;
      this._refreshDialog();
      return;
    }
    this._confirm = null;
    this._scheduleRender();
    await Promise.all([setDt("holiday_start", start.toISOString()), setDt("holiday_end", end.toISOString())]);
    // Started already: switch on now. Future start: holiday.py turns it on at the start time.
    if (start.getTime() <= Date.now()) await hass.callService("switch", "turn_on", { entity_id: ids.holiday });
  }

  _holidayPeriodText() {
    const dates = this._holidayDates();
    if (!dates) return "";
    const fmt = (d) => `${d.toLocaleDateString(this._lang, { day: "numeric", month: "short" })} ${this._time(d)}`;
    return esc(`${fmt(dates.start)} – ${fmt(dates.end)}`);
  }

  _confirmDialog() {
    const c = this._confirm;
    if (!c) return "";
    const t = this._t;
    const dates = this._holidayDates();
    const fmt = (d) => `${d.toLocaleDateString(this._lang, { day: "numeric", month: "short" })} ${this._time(d)}`;
    const canDates = !!(this._ids.holiday_start && this._ids.holiday_end);
    let body;
    let primary;
    if (!c.on) {
      const lines = [t.holidayOffText];
      if (dates) lines.push(`${t.holidayPeriod}: ${fmt(dates.start)} – ${fmt(dates.end)}`, t.holidayClears);
      body = lines.map((l) => `<p>${esc(l)}</p>`).join("");
      primary = t.holidayOffBtn;
    } else {
      const startFuture = c.useDates && c.start && new Date(c.start).getTime() > Date.now();
      const choice = canDates
        ? `<div class="radio-row" role="radiogroup">
            <label class="radio ${!c.useDates ? "on" : ""}"><input type="radio" name="ps-mode" value="manual" data-field="mode" ${!c.useDates ? "checked" : ""}>${t.holidayUntilOff}</label>
            <label class="radio ${c.useDates ? "on" : ""}"><input type="radio" name="ps-mode" value="dates" data-field="mode" ${c.useDates ? "checked" : ""}>${t.holidayWithDates}</label>
          </div>`
        : "";
      const fields = c.useDates
        ? `<div class="date-grid">
            <label>${t.holidayStart}<input type="datetime-local" data-field="start" value="${esc(c.start)}"></label>
            <label>${t.holidayEnd}<input type="datetime-local" data-field="end" value="${esc(c.end)}" min="${esc(c.start)}"></label>
          </div>
          <p>${esc(t.holidayFuture)}</p>`
        : `<p>${esc(t.holidayOnManual)}</p>`;
      body = `<p>${esc(t.holidayOnText)}</p>${choice}${fields}${c.error ? `<p class="err" role="alert">${esc(c.error)}</p>` : ""}`;
      primary = c.useDates && startFuture ? t.holidaySave : t.holidayOnBtn;
    }
    return `
      <dialog class="modal" aria-labelledby="ps-dlg-title">
        <div class="modal-in">
          <h2 id="ps-dlg-title">${c.on ? t.holidayOnTitle : t.holidayOffTitle}</h2>
          ${body}
          <div class="modal-actions">
            <button class="btn" data-action="confirm-no">${t.cancel}</button>
            <button class="btn primary" data-action="confirm-yes">${primary}</button>
          </div>
        </div>
      </dialog>`;
  }

  _helpBtn(key) {
    const open = this._helpOpen.has(key);
    return `<button class="help-btn ${open ? "on" : ""}" data-action="help" data-key="${key}" aria-expanded="${open}" aria-label="${this._t.helpLabel}">?</button>`;
  }

  _helpText(key, arg) {
    if (!this._helpOpen.has(key)) return "";
    const fn = this._t.help[key];
    return fn ? `<div class="help-text">${esc(fn(arg))}</div>` : "";
  }

  _settings() {
    const t = this._t;
    const aggr = num(this._state("aggressiveness")?.state);
    const aggrBtns = [0, 1, 2, 3, 4, 5]
      .map((n) => `<button class="seg-btn big-btn ${aggr === n ? "on accent" : ""}" data-action="aggr" data-value="${n}" aria-label="${t.aggressiveness} ${n}">${n}</button>`)
      .join("");
    const label = (key, main, sub) => `
      <div class="lbl-wrap">
        <div class="lbl-line"><span class="lbl-main">${main}</span>${this._helpBtn(key)}</div>
        ${sub ? `<div class="small muted">${sub}</div>` : ""}
      </div>`;
    const sw = (key, main, sub) => {
      const st = this._state(key);
      if (!st) return "";
      const on = st.state === "on";
      return `<div class="set-item"><div class="set-row">
          ${label(key, main, sub)}
          <button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" aria-label="${main}" data-action="toggle" data-key="${key}"><span></span></button>
        </div>${this._helpText(key)}</div>`;
    };
    const stepper = (key, main, sub, digits, unit = "") => {
      const st = this._state(key);
      if (!st) return "";
      return `<div class="set-item"><div class="set-row">
          ${label(key, main, sub)}
          <div class="stepper">
            <button data-action="step" data-key="${key}" data-dir="-1" aria-label="${main} −">−</button>
            <span>${this._fmt(st.state, digits)}${unit}</span>
            <button data-action="step" data-key="${key}" data-dir="1" aria-label="${main} +">+</button>
          </div>
        </div>${this._helpText(key, num(st.state))}</div>`;
    };
    return `
      <section class="card">
        <h2>${t.settings}</h2>
        ${this._state("aggressiveness") ? `
        <div class="set-block">
          <div class="row-head" style="margin-bottom:10px">
            <div class="lbl-line"><span class="lbl-main">${t.aggressiveness}</span>${this._helpBtn("aggressiveness")}</div>
            <span class="small muted">${aggr !== null ? t.aggrNames[aggr] || "" : ""}</span>
          </div>
          <div class="segs full">${aggrBtns}</div>
          ${this._helpText("aggressiveness", aggr ?? 0)}
        </div>` : ""}
        ${stepper("target_temperature", t.targetTemp, t.indoor, 1, "°")}
        ${sw("preheat", t.preheat, t.preheatSub)}
        ${sw("holiday", t.holiday, this._holidayPeriodText() || t.holidaySub)}
        ${stepper("house_inertia", t.ramp, t.rampSub, 1)}
        ${stepper("summer_threshold", t.summer, t.summerSub, 1, "°")}
      </section>`;
  }

  _render() {
    if (!this._hass) return;
    const t = this._t;
    if (this._entries === null) {
      this.shadowRoot.innerHTML = `${this._style()}<div class="page"><div class="muted">${t.loading}</div></div>`;
      return;
    }
    const ctrl = this._state("control");
    if (!ctrl) {
      this.shadowRoot.innerHTML = `${this._style()}<div class="page">${this._header(null)}<div class="card muted">${t.notFound}</div></div>`;
      return;
    }
    this._loadStats();
    this._loadHistory();
    const sig = this._signature();
    if (sig === this._lastSig) return;
    if (this._confirm && this.shadowRoot.querySelector(".modal")) return; // keep the open dialog intact
    this._lastSig = sig;

    const a = ctrl.attributes || {};
    const mode = a.mode || "normal";
    const color = MODE_COLOR[mode] || MODE_COLOR.normal;
    const fake = num(ctrl.state);
    const out = num(a.outdoor_temperature);
    const indoor = num(a.indoor_temperature);
    const target = num(a.target_temperature);
    const outlook = this._state("outlook");
    const preheatOn = this._state("preheat")?.state === "on";
    const priceUnit = esc(a.current_price_unit || "");
    const catTxt = t[a.price_category] || "";
    const diff = (x, y) => (x !== null && y !== null ? `${x - y >= 0 ? "+" : "−"}${this._fmt(Math.abs(x - y))}°` : "");
    const updated = a.last_updated ? this._time(a.last_updated) : "–";

    const entryTabs =
      (this._entries || []).length > 1
        ? `<div class="segs">${this._entries.map((e, i) => `<button class="seg-btn ${i === this._entryIndex ? "on" : ""}" data-action="entry" data-value="${i}">${esc(e.title)}</button>`).join("")}</div>`
        : "";

    this.shadowRoot.innerHTML = `
      ${this._style()}
      <div class="page">
        ${this._header({ mode, color })}
        ${entryTabs}
        <div class="tiles kpis">
          <div class="card tile">
            <div class="cap">${t.toPump}</div>
            <div class="huge" style="color:${color}">${this._fmt(fake)}°</div>
            <div class="small muted">${t.realOut} ${this._fmt(out)}° · ${diff(fake, out)}</div>
          </div>
          <div class="card tile">
            <div class="cap">${t.indoor}</div>
            <div class="huge">${this._fmt(indoor)}°</div>
            <div class="small muted">${t.target} ${this._fmt(target)}° · ${diff(indoor, target)}</div>
          </div>
          <div class="card tile">
            <div class="cap">${t.priceNow}</div>
            <div class="huge">${this._fmt(a.current_price, 2)}<span class="unit"> ${priceUnit}</span></div>
            <div class="small" style="color:${CAT_COLOR[a.price_category] || "var(--secondary-text-color)"}">${catTxt} · P30 ${this._fmt(a.p30, 2)} / P80 ${this._fmt(a.p80, 2)}</div>
          </div>
          ${outlook ? `
          <div class="card tile">
            <div class="cap">${t.outlook}</div>
            <div class="huge">${this._fmt(outlook.attributes?.night_min_temp)}°</div>
            <div class="small muted">${t.nightMin} · ${esc(outlook.state)}</div>
          </div>` : ""}
        </div>

        <div class="layout">
          <main>
            <section class="card">
              <h2>${t.next24}</h2>
              ${this._priceChart(a, preheatOn)}
            </section>
            <section class="card why">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 8v5"></path><path d="M12 16h.01"></path></svg>
              <div><h2>${t.why}</h2><p>${this._explain(mode, a)}</p></div>
            </section>
            ${this._historySection()}
            ${this._savingsSection()}
            ${this._diagSection()}
          </main>
          <aside>
            ${this._settings()}
            <section class="card">
              <h2>${t.status}</h2>
              <div class="stat-row"><span>${t.updated}</span><span>${updated}</span></div>
              <div class="stat-row"><span>Status</span><span>${esc(a.status || "–")}</span></div>
              <div class="stat-row"><span>${t.learning}</span><span>${this._fmt(a.thermal_confidence_percent, 0)} %</span></div>
            </section>
          </aside>
        </div>
      </div>`;

    if (this._confirm) {
      this._refreshDialog();
      this.shadowRoot.querySelector('.modal [data-action="confirm-no"]')?.focus();
    }

    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
  }

  _header(info) {
    const t = this._t;
    const pill = info
      ? `<div class="pill" style="color:${info.color};border-color:${info.color}"><span class="dot" style="background:${info.color}"></span>${esc(t.modes[info.mode] || info.mode)}</div>`
      : "";
    return `
      <header>
        <div class="title">
          ${this._narrow ? "<ha-menu-button></ha-menu-button>" : ""}
          <h1>${t.title}</h1>
        </div>
        ${pill}
      </header>`;
  }

  _style() {
    return `<style>
      :host {
        display: block;
        --ps-card: var(--card-background-color, #1c1f24);
        --ps-track: var(--secondary-background-color, #2a2e35);
        --ps-radius: var(--ha-card-border-radius, 14px);
        background: var(--primary-background-color);
        color: var(--primary-text-color);
        min-height: 100vh;
        font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif);
      }
      * { box-sizing: border-box; }
      .page { max-width: 1360px; margin: 0 auto; padding: clamp(12px, 3vw, 32px); display: flex; flex-direction: column; gap: 16px; }
      header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
      .title { display: flex; align-items: center; gap: 8px; }
      h1 { margin: 0; font-size: 24px; font-weight: 600; }
      h2 { margin: 0 0 12px; font-size: 16px; font-weight: 600; }
      .pill { display: inline-flex; align-items: center; gap: 8px; padding: 6px 14px; border-radius: 999px; border: 1px solid; font-weight: 600; font-size: 14px; }
      .dot { width: 8px; height: 8px; border-radius: 50%; }
      .card { background: var(--ps-card); border-radius: var(--ps-radius); padding: 18px; border: 1px solid var(--divider-color, transparent); box-shadow: var(--ha-card-box-shadow, none); }
      .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
      .kpis { grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); }
      .tile .cap, .cap { font-size: 12px; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .05em; }
      .huge { font-size: clamp(28px, 6vw, 36px); font-weight: 700; margin: 4px 0 2px; }
      .big { font-size: 26px; font-weight: 700; margin-top: 4px; }
      .unit { font-size: 15px; font-weight: 500; color: var(--secondary-text-color); }
      .small { font-size: 13px; }
      .muted { color: var(--secondary-text-color); }
      .layout { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
      main { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
      aside { flex: 1 1 300px; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
      .chart { display: grid; gap: 1px; align-items: end; height: 200px; }
      .chart .bar { border-radius: 3px 3px 1px 1px; min-width: 0; }
      .labels, .planrow { display: grid; gap: 1px; }
      .labels { margin-top: 6px; }
      .lbl { font-size: 11px; color: var(--secondary-text-color); overflow: visible; white-space: nowrap; }
      .planrow .seg { height: 10px; border-radius: 2px; }
      .legend { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 12px; font-size: 12px; color: var(--secondary-text-color); align-items: center; }
      .legend span { display: inline-flex; align-items: center; gap: 6px; }
      .legend i { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
      .legend i.dash { width: 16px; height: 0; border-top: 2px dashed var(--primary-text-color); border-radius: 0; }
      .legend .sep { width: 1px; height: 12px; background: var(--divider-color); }
      .why { display: flex; gap: 12px; align-items: flex-start; }
      .why svg { flex: none; margin-top: 2px; color: var(--secondary-text-color); }
      .why h2 { margin-bottom: 4px; font-size: 15px; }
      .why p { margin: 0; line-height: 1.55; }
      .row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; margin-bottom: 14px; }
      .row-head h2 { margin-bottom: 4px; }
      .segs { display: inline-flex; gap: 4px; background: var(--ps-track); padding: 4px; border-radius: 10px; flex-wrap: wrap; }
      .segs.full { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); width: 100%; }
      .seg-btn { border: none; background: transparent; color: var(--primary-text-color); font: inherit; font-size: 13px; font-weight: 600; min-width: 52px; height: 36px; border-radius: 7px; cursor: pointer; padding: 0 10px; }
      .seg-btn.on { background: var(--ps-card); }
      .seg-btn.on.accent { background: var(--primary-color); color: var(--text-primary-color, #fff); }
      .big-btn { height: 44px; font-size: 15px; min-width: 0; }
      .chart-wrap { position: relative; }
      .collecting { margin: 4px 0 10px; }
      .sv-chart { position: relative; margin-top: 30px; }
      .sv-axis-unit { position: absolute; top: -22px; left: 0; font-size: 11px; }
      .sv-bars { position: absolute; inset: 0; display: grid; gap: 3px; }
      .sb { position: relative; min-width: 0; max-width: 36px; width: 100%; justify-self: center; }
      .sb > div { position: absolute; left: 0; right: 0; border-radius: 3px; opacity: .9; }
      .sb:hover > div { opacity: 1; }
      .sv-labels { display: grid; gap: 3px; margin: 6px 0 0 40px; font-size: 11px; color: var(--secondary-text-color); text-align: center; white-space: nowrap; }
      .chart-wrap svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
      .note { margin-top: 12px; }
      .set-block { margin-bottom: 8px; }
      .set-item { border-top: 1px solid var(--divider-color); }
      .set-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 56px; padding: 6px 0; }
      .lbl-line { display: flex; align-items: center; gap: 6px; }
      .help-btn { flex: none; width: 22px; height: 22px; border-radius: 50%; border: 1px solid var(--divider-color); background: transparent; color: var(--secondary-text-color); font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; padding: 0; line-height: 1; position: relative; }
      .help-btn::after { content: ""; position: absolute; inset: -11px; }
      .help-btn.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
      .help-text { font-size: 13px; line-height: 1.5; color: var(--secondary-text-color); background: var(--ps-track); border-radius: 8px; padding: 10px 12px; margin: 0 0 10px; }
      .set-block .help-text { margin-top: 10px; }
      .lbl-main { font-size: 14px; font-weight: 500; }
      .switch { flex: none; width: 52px; height: 30px; border-radius: 999px; border: none; padding: 3px; cursor: pointer; display: flex; justify-content: flex-start; background: var(--ps-track); }
      .switch.on { justify-content: flex-end; background: var(--primary-color); }
      .switch span { width: 24px; height: 24px; border-radius: 50%; background: #fff; display: block; }
      .stepper { display: flex; align-items: center; gap: 6px; }
      .stepper button { width: 44px; height: 44px; border: none; border-radius: 10px; background: var(--ps-track); color: var(--primary-text-color); font-size: 20px; cursor: pointer; }
      .stepper span { min-width: 48px; text-align: center; font-weight: 600; }
      .stat-row { display: flex; justify-content: space-between; gap: 12px; padding: 9px 0; border-top: 1px solid var(--divider-color); font-size: 14px; }
      .stat-row span:last-child { color: var(--secondary-text-color); text-align: right; overflow-wrap: anywhere; }
      .chart .bar.now { opacity: 1; animation: ps-pulse 1.6s ease-in-out infinite; box-shadow: 0 0 0 2px var(--primary-text-color); }
      @keyframes ps-pulse { 0%, 100% { filter: brightness(1); } 50% { filter: brightness(1.6); } }
      @media (prefers-reduced-motion: reduce) { .chart .bar.now { animation: none; } }
      .nowline { position: absolute; top: -18px; bottom: 0; width: 0; border-left: 2px solid var(--primary-text-color); pointer-events: none; }
      .nowline span { position: absolute; top: 0; left: 4px; font-size: 11px; font-weight: 600; white-space: nowrap; background: var(--ps-card); padding: 0 4px; border-radius: 4px; }
      section.card > .chart-wrap { margin-top: 22px; }
      .hov { position: relative; touch-action: pan-y; }
      .lc { position: relative; margin-left: 40px; }
      .lc svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
      .phase { position: absolute; top: 0; bottom: 0; }
      .phase.nodata { background: repeating-linear-gradient(135deg, var(--ps-track) 0 4px, transparent 4px 10px); opacity: .6; display: flex; align-items: flex-end; justify-content: center; overflow: hidden; }
      .phase.nodata span { font-size: 11px; color: var(--secondary-text-color); padding-bottom: 4px; white-space: nowrap; }
      .lc .nowline { top: -6px; }
      .lc .nowline span { top: -14px; }
      .diag-toggle { background: none; border: 0; color: inherit; font: inherit; padding: 6px 0; min-height: 44px; display: flex; align-items: center; gap: 10px; cursor: pointer; text-align: left; }
      .diag-toggle .chev { width: 14px; color: var(--secondary-text-color); }
      .diag-title { display: block; font-size: 16px; font-weight: 600; }
      .diag-toggle .small { display: block; }
      .diag-copy { background: var(--ps-track); }
      .diag-body { display: flex; flex-direction: column; gap: 24px; margin-top: 14px; }
      .diag-block h3 { margin: 0 0 2px; font-size: 14px; font-weight: 600; }
      .diag-block .hov { margin-top: 10px; }
      .dtiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
      .dtile { background: var(--ps-track); border-radius: 10px; padding: 10px 12px; }
      .dval { font-size: 20px; font-weight: 600; margin: 2px 0; white-space: nowrap; }
      .mbar { height: 4px; background: var(--divider-color); border-radius: 2px; margin-top: 6px; overflow: hidden; }
      .mbar div { height: 100%; border-radius: 2px; }
      .pstrip { position: relative; height: 10px; margin: 6px 0 0 40px; border-radius: 3px; overflow: hidden; background: var(--ps-track); }
      .pstrip div { position: absolute; top: 0; bottom: 0; }
      .evlog { margin-top: 8px; border-top: 1px solid var(--divider-color); }
      .ev { display: grid; grid-template-columns: 52px 10px minmax(0, 150px) minmax(0, 1fr); gap: 10px; align-items: center; padding: 7px 0; border-bottom: 1px solid var(--divider-color); font-size: 13px; }
      .ev b { font-weight: 600; }
      .evt { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
      .ev .dot { width: 10px; height: 10px; border-radius: 50%; }
      @media (max-width: 600px) { .ev { grid-template-columns: 46px 10px minmax(0, 1fr); } .ev .muted { grid-column: 3; } }
      .legend i.plan-key { background: repeating-linear-gradient(135deg, var(--secondary-text-color) 0 3px, transparent 3px 6px); }
      .hist-sum { display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 13px; color: var(--secondary-text-color); margin-bottom: 14px; }
      .hist-sum b { color: var(--primary-text-color); font-weight: 600; margin-left: 4px; }
      .hist-sum .dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
      .gl { position: absolute; left: 0; right: 0; border-top: 1px solid var(--divider-color); }
      .gl.zero { border-top: 1px solid var(--secondary-text-color); }
      .gl span { position: absolute; right: calc(100% + 6px); top: -8px; font-size: 11px; color: var(--secondary-text-color); white-space: nowrap; }
      .legend.compact { margin: 8px 0 0 40px; gap: 12px; }
      .ticks { position: relative; height: 16px; margin: 6px 0 0 40px; }
      .ticks span { position: absolute; transform: translateX(-50%); font-size: 11px; color: var(--secondary-text-color); }
      .cursor { position: absolute; top: 0; bottom: 52px; width: 0; border-left: 1px dashed var(--primary-text-color); pointer-events: none; }
      .readout { position: absolute; top: 8px; z-index: 2; pointer-events: none; background: var(--ps-card); border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; font-size: 12px; line-height: 1.5; box-shadow: 0 4px 16px rgba(0,0,0,.25); white-space: nowrap; }
      dialog.modal { background: var(--ps-card); color: var(--primary-text-color); border: 1px solid var(--divider-color); border-radius: var(--ps-radius); padding: 0; max-width: min(420px, calc(100vw - 32px)); width: 100%; box-shadow: 0 12px 40px rgba(0, 0, 0, .4); }
      dialog.modal::backdrop { background: rgba(0, 0, 0, .55); }
      .modal-in { padding: 22px; }
      .modal h2 { font-size: 18px; margin: 0 0 10px; }
      .modal p { margin: 0 0 10px; line-height: 1.5; color: var(--secondary-text-color); font-size: 14px; }
      .radio-row { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; background: var(--ps-track); padding: 4px; border-radius: 10px; margin: 6px 0 12px; }
      .radio { display: flex; align-items: center; justify-content: center; min-height: 40px; border-radius: 7px; font-size: 14px; font-weight: 600; cursor: pointer; text-align: center; padding: 0 8px; }
      .radio input { position: absolute; opacity: 0; pointer-events: none; }
      .radio.on { background: var(--ps-card); }
      .radio:focus-within { outline: 2px solid var(--primary-color); outline-offset: 1px; }
      .date-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; margin-bottom: 10px; }
      .date-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color); }
      .date-grid input { min-height: 44px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--ps-track); color: var(--primary-text-color); font: inherit; padding: 0 10px; color-scheme: dark light; }
      .modal .err { color: #ef5350; }
      .modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
      .btn { min-height: 44px; padding: 0 18px; border-radius: 10px; border: 1px solid var(--divider-color); background: transparent; color: var(--primary-text-color); font: inherit; font-weight: 600; cursor: pointer; }
      .btn.primary { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
      button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    </style>`;
  }
}

if (!customElements.get("pumpsteer-panel")) {
  customElements.define("pumpsteer-panel", PumpSteerPanel);
}
