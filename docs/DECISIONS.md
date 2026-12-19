---
layout: default
title: Design Decisions
nav_order: 12
---

# ⚖️ Design Decisions
{: .no_toc }

This document records *why* key design decisions were made — not what the code does
(that belongs in comments and Architecture), but the reasoning behind choices where
a different approach was considered and rejected.

Use this to avoid relitigating settled questions and to understand the trade-offs
before proposing changes.

<details open markdown="block">
  <summary>Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## PI Controller

### Why freeze the integral during braking, not decay or reset

**Decision:** `brake_behavior = "freeze"` — integral is held constant while the brake
is active.

**Alternatives considered:**
- `decay` — integral slowly decreases toward zero during braking
- `reset` — integral is zeroed when braking starts

**Why freeze wins:**
The house loses heat while the brake is active, particularly in autumn/winter/spring.
When the brake releases, the PI needs an accurate picture of how much heating was
required *before* the brake — the frozen integral provides exactly that.

Decaying the integral means the PI underestimates demand when it takes over again,
causing a lag before comfort is restored. This lag is more harmful in cold weather,
which is precisely when the brake is most likely to be used.

Resetting is even worse — the PI starts from zero with no memory of prior thermal demand.

**Conclusion:** Freeze is the correct behavior for the target climate (Swedish winters).

---

## Price Classification

### Why thresholds are cached per calendar day

**Decision:** P30 and P80 thresholds are computed once per calendar day and cached.
They do not update during the day even if new price data arrives.

**Problem this solves:**
Recomputing thresholds hourly caused mid-slot reclassification. P80 could shift just
enough during an ongoing expensive slot to flip it to "normal", releasing the brake
unexpectedly mid-hour. This produced erratic behavior that was hard to diagnose.

**Why per-day caching is stable:**
Price data for tomorrow arrives at ~13:00 CET. At that point the cache refreshes for
the next midnight boundary anyway. Within a single day, the shape of the price curve
is known and stable — there is no good reason to reclassify slots that are already
in progress.

**Side effect:** If price data arrives significantly late (e.g. sensor unavailable at
midnight), the previous day's thresholds remain until data is available. This is
acceptable — stale thresholds are better than mid-slot reclassification.

---

### Why hybrid history/horizon weighting is not yet implemented

**Status: constants exist, not applied.**

`HISTORY_WEIGHT` and `HORIZON_WEIGHT` are defined in `settings.py` (both 0.50) but
are not applied. The current logic uses **today's known prices only** — consistent with
how Ngenic/Tibber classify prices relative to the current day's spread.

**Intended future design:**
```
P80_hybrid = HISTORY_WEIGHT × P80_history + HORIZON_WEIGHT × P80_today_tomorrow
```

Pure history problem: thresholds adapt slowly during prolonged cheap periods.
Pure horizon problem: thresholds become volatile on a single high-price day.
A 50/50 blend would balance stability and daily adaptability.

This is unfinished work — do not treat it as implemented behavior.

---

## Brake Mechanics

### Why dt is capped at 60 seconds in the brake ramp

**Decision:** `dt_s = min(actual_dt, 60)` in `_update_brake_ramp()`.

**Problem this solves:**
After an HA restart or a long gap between polling cycles, `actual_dt` could be many
minutes. Without the cap, a single ramp step would jump the brake factor by a large
amount — effectively skipping the ramp entirely.

The cap ensures the ramp always advances by at most one polling cycle worth of progress
per step, regardless of how much real time has passed.

**Why 60 seconds:** The polling interval is approximately 60 seconds. Capping at 60s
means the worst case is one "missed" cycle — imperceptible in practice.

---

### Why brake hold exists

**Decision:** A non-expensive gap is bridged only when the next expensive period begins within
the bridge window `max(BRAKE_HOLD_MINUTES, ramp_in + ramp_out)` — 30 min at default
inertia. Otherwise the brake starts ramping out immediately.

**Problem this solves:**
Price data at 15-minute resolution can produce alternating expensive/cheap/expensive
slots within a longer expensive block. Without hold, the brake would ramp out during
the cheap dip and then immediately ramp in again — causing oscillation and extra wear.

30 minutes covers two 15-minute cheap slots — enough to bridge typical intra-block
dips without allowing a distant expensive period, for example several hours away, to
keep the system unnecessarily braked.

**Bridge window scales with house inertia:**
The effective window is `max(BRAKE_HOLD_MINUTES, ramp_in + ramp_out)`. If the next
expensive period starts before the brake could ramp fully out and back in, releasing
gains almost nothing. Example with inertia 6 (ramp_in 36, ramp_out 18) and a 45-minute
dip under a fixed 30-minute window: the brake released (and preheat could wipe it
instantly), then pre-brake started ramping in again 36 minutes before the next
expensive slot — only ~9 minutes of real release, paid for with a full brake rebuild.
At default inertia (2.0) the window stays 30 minutes, so behaviour is unchanged.

**Factor behavior during a bridge:**
The current brake factor is held constant. A bridge is not treated as a new brake
request, because doing so would continue ramping the brake upward during a cheap/normal
slot instead of merely preserving the existing brake state.

**When hold is bypassed:**
If `indoor < comfort_floor`, hold is set to 0 and the brake releases immediately
regardless of the hold timer. Comfort always takes precedence.

---

## Block Structure

### Why pre-brake (5a) and preheat-boost (5b) are separate blocks

**Decision:** Two distinct blocks with different trigger conditions and different mode
strings (`pre_braking` vs `preheating`).

**Pre-brake (5a):**
- Pure price signal: imminent expensive period within `ramp_in` minutes
- No forecast dependency
- Still subject to the same comfort floor as active braking
- Goal: brake at full factor exactly when the expensive slot starts, without sacrificing the configured comfort floor

**Preheat-boost (5b):**
- Forecast signal: imminent expensive period AND cold weather coming
- Only makes sense when cold — boosting in warm weather wastes energy
- Goal: pre-charge the house with thermal mass

**Why they were previously confused:**
Both used to share the `"preheating"` mode string, making it impossible to distinguish
them in logs, dashboards, or notification triggers. Separating them makes the state
machine explicit and testable.

**Why 5a must not be forecast-gated:**
Forecast data can be unavailable (misconfigured sensor, API outage). Gating 5a on
forecast would cause the brake to miss its window whenever forecast is unavailable.

**Why the comfort floor still applies to 5a:**
Pre-brake is only an early phase of the same heat-reduction strategy used during an
expensive slot. Starting that reduction when the house is already below its configured
comfort floor would make the price signal override comfort. Therefore the comfort floor
blocks a new pre-brake and causes an existing pre-brake ramp to release.

---

### Why preheat headroom follows saving level and tapers gradually

**Decision:** Preheat may charge the house slightly above the normal target, but the
maximum allowed headroom is tied to saving level: 0.0, 0.3, 0.5, 0.7, 1.0 and 1.5 °C
for levels 0 through 5.

**Reasoning:**
Preheating is useful only if the house can store heat before a more expensive period.
Stopping all extra heat exactly at target wastes some of that thermal storage
opportunity. Allowing unlimited over-temperature would do the opposite: it could spend
cheap electricity on heat that is not needed and reduce comfort.

The saving level already expresses how strongly the user wants PumpSteer to trade
temperature variation for cost optimization, so the same intent should bound both the
lower comfort floor and the upper preheat allowance.

**Why taper instead of a hard switch:**
Below target, the full forecast-derived preheat boost is allowed. Between target and
`target + headroom`, the extra boost is reduced linearly. At the ceiling, extra boost
is zero. This avoids a sharp on/off transition around the upper temperature limit while
leaving the ordinary PI loop in control of baseline comfort.

---

### Why house thermal mass controls pre-brake lead time, not whether braking occurs

**Decision:** The house inertia slider affects ramp timing, not braking eligibility.

**Reasoning:**
- Price logic decides **if** a slot is expensive enough to brake
- House thermal mass decides **how early** the ramp must begin

A thermally heavy house starts pre-braking earlier to have the brake fully engaged when
the slot starts. A light house can wait longer and still reach the same state in time.

Letting thermal mass decide whether braking is active would mix plant dynamics with
price classification — harder to explain, harder to tune.

---

## Forecast and Thermal Model

### Why ThermalOutlook actively gates and scales preheat

**Decision:** Use `ThermalOutlook.preheat_worthwhile` to gate block 5b and
`preheat_strength` to scale the available boost whenever ThermalOutlook can be built.
Use the simpler cold-forecast heuristic only as a fallback.

**Reasoning:** A binary "cold/not cold" check throws away useful information about the
duration and strength of the coming cold period. ThermalOutlook already summarizes the
forecast into explainable attributes, so reusing those attributes avoids a second,
competing forecast interpretation.

This does not turn ThermalOutlook into a feedback controller. PI remains the comfort
loop, price still decides when an expensive period matters, and ThermalOutlook only
modulates the bounded preheat overlay.

---

### Why ThermalModel may fit automatically but not control braking yet

**Decision:** Collect cooling samples during braking and fit `thermal_k` after a
completed brake phase when at least 20 valid samples are available, but keep the fitted
model out of the active brake-depth decision for now.

**Reasoning:** Fitting the model is observational: it improves diagnostics without
changing heating behavior. Using a fitted model to reduce heat is a higher-risk step
because a poor fit could affect comfort.

The rollout order is therefore:

1. collect samples
2. fit and persist `thermal_k`
3. validate predicted temperature drop against real production data
4. expose diagnostic brake-safety information
5. only then consider bounded assistance to brake depth

The hard comfort floor remains authoritative regardless of any future model assistance.

---

## Output-path Safety

### Why Ohmigo Relay Guard is separate from PumpSteer control

**Decision:** Relay Guard may recover a configured physical Active/Bypass relay, but it
must not participate in PI, price classification, forecast decisions or virtual
temperature calculation.

**Reasoning:** These are different responsibilities:

```text
PumpSteer control → calculates virtual outdoor temperature
Ohmigo Push       → decides whether PumpSteer sends it
Relay Guard       → keeps the configured Active signal path available
```

Recovery is fail-closed: the guard acts only when it is armed, Ohmigo Push explicitly
reports on and the relay explicitly reports off. Unknown/unavailable state never causes
a command. A successful service call is not success until the relay itself reports on.

This separation also explains why `safe_mode` alone does not disable Relay Guard:
PumpSteer may still be forwarding the real outdoor temperature through the same physical
Active path.

### Why numeric temperature movement does not enter Safe Mode

**Decision:** Distinguish invalid source/configuration state from a changed
numeric reading from the same qualified sources. Refresh valid readings before
calculation; retain the 0.1 °C tolerance for an already calculated physical
command. Beyond that tolerance, pending stale writes are blocked, but the
completed calculation remains available and the receiver state is unverified.
The next calculation uses new readings. Invalidated writes cannot revive;
actual invalidation remains sticky even after a numeric change.

**Reasoning:** A normal sensor report during a blocking service call is not a
sensor failure. Treating every numeric mismatch as Safe Mode discarded valid
control/price attributes once per output cycle and interrupted preheating.
Keeping receiver authorization separate preserves the existing Relay Guard
protection. A calculated virtual temperature does not prove a physical write
or an Active relay renewal.

### Why short safe-mode outages keep controller memory

**Decision:** Safe mode freezes the PI integral and the brake/preheat ramps for up to
30 minutes after the last regular output instead of resetting them on entry. The age is
checked both while safe mode lasts and when regular control resumes. Restored brake state
after a restart follows the same rule, using the persisted time of the last regular
output. Restoring PI memory does not reconstruct the previous error: the first
derivative calculation establishes a new baseline, then normal derivative
behavior resumes. The default Kd is zero.

**Reasoning:** Safe mode is entered for causes that are usually brief: a sensor that
drops out for seconds, the wait for fresh reports after a restart, or a price list that
rolls over a few seconds after midnight. Resetting on each of these restarted an active
brake from zero (up to an hour of weaker braking) and discarded PI history every night.
What safe mode sends is unchanged — real outdoor passthrough or nothing — so held memory
never drives output while inputs are invalid. After a long outage the old state no longer
describes the house, so the controller starts clean.

---

## Panel and Savings Estimate

### Why the sidebar panel and Estimated Savings are observational and opt-in

**Decision:** The sidebar panel is off by default and display only; settings changed
there go through the normal PumpSteer number and switch entities. The Estimated Savings
sensor receives samples from the controller but nothing in the control loop reads it.

**Reasoning:** The control loop must stay explainable from its inputs alone. A UI or a
savings figure that could feed back into decisions would break that. Keeping both
outside the loop also means a frontend failure or a poor savings assumption can never
change heating behavior: the panel is loaded lazily and a failure only logs a warning.

**Why savings is an estimate and marked beta:** Nobody can observe the same day without
PumpSteer. The sensor values only the *shift* of energy in time against today's mean
price, using a user-tunable `savings_kwh_per_c_hour` assumption. That keeps it
conservative and explainable, but it is not a measurement, so it carries `beta: true`
and can be disabled like any entity.

---

## Summer Mode

### Why summer mode is the highest-priority control branch

**Decision:** After required input validation, summer mode short-circuits the remaining
control branches and passes through the real outdoor temperature unchanged.

**Reasoning:**
In summer, the heat pump may be in passive cooling or off entirely. Any fake temperature
offset — whether from PI, brake, or preheat — is meaningless or harmful. The heat
pump's own summer logic handles this correctly; PumpSteer should stay completely out
of the way.

Once required indoor/outdoor and price inputs have been validated, summer mode is
checked before PI, precool, brake and preheat decisions because those offsets are not
useful when the heat pump should be operating on its own summer logic.

Input validation still occurs first in the current implementation. Missing required
inputs can therefore enter `safe_mode` before the summer branch is reached.

---

## Comfort Floor

### Why comfort floor is indexed by aggressiveness, not a separate setting

**Decision:** `COMFORT_FLOOR_BY_AGGRESSIVENESS` is a fixed list indexed by the
aggressiveness slider (0–5), not a separate configurable value.

**Reasoning:**
Aggressiveness already expresses the user's intent about trading comfort for savings.
Coupling the comfort floor to aggressiveness makes behavior consistent with that intent.

Separating the two would create a configuration space where contradictory settings are
possible (e.g. high aggressiveness but a tight comfort floor that releases the brake
immediately). Coupling them prevents that confusion.

---

## HA Compatibility

### Why `get_forecasts` service call instead of `state_attr(..., 'forecast')`

**Decision:** Use `hass.services.async_call("weather", "get_forecasts", ...)`.

**Reason:** `state_attr(entity, 'forecast')` stopped working in HA 2026.2. The
forecast attribute was removed from entity state and is now only accessible via the
dedicated service call. The service call approach is forward-compatible.

---

### Why constants in `settings.py` require a full restart

**Decision:** Module-level `Final` constants are evaluated once at import time.

**Implication:** Changing a constant requires a full HA restart, not just a reload.
Integration reload re-instantiates the integration but does not re-import already-loaded
Python modules.

Most options are read from the current config entry on each update and take effect after
saving. Changing the configured Relay Guard relay is special: the integration reloads so
listeners can be rebuilt for the new relay entity.

---

## Optional Domestic Hot Water

### Why the first release publishes advisory requests only

**Decision:** WaterSteer's final safety-reviewed intent is exposed as a
`binary_sensor` request. PumpSteer does not operate a DHW relay, heat-pump
setting, extra-hot-water switch or immersion heater. This keeps hardware
ownership, fail-safe wiring and crash recovery outside the first integration
release. External automations need an independent physical watchdog and must
give the heat pump's hygiene cycle and manual control priority.

### Why hot water keeps its own models and safety state

**Decision:** Tank learning, usage profiles, planning, hold timing and storage
belong to an optional coordinator. It starts only when enabled and reloads when
its source sensors change. The house PI controller and tank planner never share
control state. The 12-hour absolute block-request limit complements WaterSteer's
existing below-target limit, and persisted hold/lockout timing is treated
conservatively after malformed storage or a sensor change.

### Proposed installation profile (pending separate approval)

Keep 40/45/50/55 °C as the default control profile. Offer one optional
higher comfort reserve that raises the comfort floor and normal target by
the same installer-confirmed offset, bounded below the precharge target.
Confirm the chosen tank probe and its position against observed pump cycles
before enabling this profile. An incompatible probe or heating range calls
for observation only. Learning must never lower a floor. These parameters
describe the probe reading and do not establish tank hygiene.

### Why advisory requests have an explicit validity lease

**Decision:** A block or extra-hot-water request expires after 90 seconds,
three normal update intervals. Expiry publishes an off state even if the next
calculation never runs. Unload and reload revoke before removing entities.
The timer is local to Home Assistant and is not a physical crash watchdog.

**Decision:** A tank report and actual value change must both be within two
hours for blocking. Home Assistant's repeated reports of the same state do
not independently prove a fresh temperature measurement. Change-only sensors
are accepted after a change, then fail open when the value ages out. A
configured hygiene-program signal vetoes blocking when active or unreliable;
without a signal, hygiene status is unverified and physical actuation needs a
separate verified override.

---

### Why options are read via `cfg.get()` on every cycle

**Decision:** All tunable parameters are read from `config_entry.options` on each
`_do_update()` call.

**Reason:** Changes made via the options flow can be used on the next update without a
full Home Assistant restart. Reading current entry data also avoids stale cached values
when options change. Hardware-listener changes that require re-registration may still
trigger an integration reload.

---

### Why WaterSteer has control modes (2026-12-17)

**Decision:** An optional `hot_water_control_mode` selects how the advisory
signals are meant to be used. *Heat pump – block only* (`block_only`) is the
default and is exactly the earlier behavior, including `extra_requested` for
critical recovery, boost and comfort recovery the heat pump does not start on
its own. *Heat pump – block and extra hot water* (`block_and_extra`) also lets
the existing charge supervision request extra hot water for price-planned
charges, after the heat pump has had its learned start delay to start by
itself. The panel and the options dialog warn that this can engage the
immersion heater. Missing or unknown values mean block only. Changing the mode
restarts the module; learning and safety storage are kept. Proactive extra hot
water before the heat pump's own start temperature is not part of this mode.

### Why direct ON/OFF control is a separate decision with ON as its safe state (2026-12-17)

**Decision:** *Direct ON/OFF control* (`direct_on_off`) serves plain electric
water heaters. It reuses the whole optimization chain (thermal model,
learning, demand forecast, price plan, horizon optimizer, shadow veto, safety
supervisor, request lease) and translates the final supervised intent into
`binary_sensor.pumpsteer_dhw_heating_requested`. It is not an inverted block:
critical and comfort recovery, planned charges and normal operation below the
normal target request heating; a supervised hold and a tank at or above the
normal target with an optimizer "nothing needed" reason request a pause. Every
other reason, including every fail-open, guard, hold limit and unknown reason,
requests heating so that the heater's own thermostat decides. Fallback,
expiry, revoke and errors therefore publish ON, the 90-second lease applies to
OFF decisions, and the 12-hour absolute hold limit applies to an OFF hold.

Block and extra hot water are always off in this mode, and the heating entity
exists only in this mode, so a heater can never be wired to a signal that
stays off. Leaving the mode removes its registry entry, because an orphaned
unavailable entity would have to be read as ON.

In direct mode the charge supervision has no self-start learning, no extra hot
water assist and no stall assist. A charge ends at its target, after 3 hours,
or when the observed heater power has stayed at zero for 15 minutes. A missing
temperature rise alone is never treated as proof that the thermostat has
switched off. Start delays measured from heater power are stored apart from
the heat pump's. Observed production does not cancel a hold in this mode; it
still does in the heat pump modes, where a running heat pump cycle is never
interrupted. The heater's thermostat, overheating protection, hygiene
functions and an independent watchdog that works without Home Assistant
remain required and are documented in the README.

---

## Outdoor Temperature Source

### Why the weather entity can be an outdoor source (2026-12-17)

**Decision:** A new optional `outdoor_source_mode` offers *Own sensors*
(default, unchanged primary/backup behavior), *Weather only* and *Weighted
combination*. The weather source is the existing `weather_entity`; no new
entity key is added. In weighted mode the weather is weighted against the
primary/backup pair as one source, so Primary/Backup keeps its meaning.
Weather only is allowed without an own sensor, also in the initial setup
dialog, with a warning in the panel and dialog texts;
own sensors are then an optional fallback. Weather is treated as unavailable
when its last report is older than 2 hours (weather integrations poll
periodically, so report age reflects provider health), when restored, outside
−50…+50 °C or in an unsupported unit. Weather rejoins after two healthy cycles
when an own sensor is available, the same hysteresis as primary/backup
failback. A change of contributing sources cancels an active thermal
validation session; learning data is never reset or migrated. Relay Guard also
watches the weather entity in weather and weighted modes. A missing mode means
*Own sensors*, so existing installations are unaffected. Approved by the
owner on 2026-12-17 (recommended options: pair weighted as one source,
weather only allowed with a warning, 2 h freshness limit).

**Reason:** Users without a reliable outdoor sensor, or with a sensor in sun
or shelter, asked to use the forecast provider's current temperature. Keeping
the default unchanged and reusing the weighting principle avoids surprises for
existing users. The heat pump curve follows the selected value, so the panel
shows the weather/own-sensor difference before saving.

## Panel naming and navigation

### Why WaterSteer is the visible name of the hot water feature

**Decision:** The optional domestic hot water feature is presented as
**WaterSteer** in Swedish and English: the panel tab, enable toggle, plan,
history and Debug headings, status texts, the options-dialog label and the
translated names of its status, confidence, request and safety entities.
Descriptive "hot water"/"varmvatten" wording stays where it names a physical
quantity or sensor (tank temperature, production, extra hot water, hygiene,
chart lanes, "DHW temperature", "DHW remaining").

**Reason:** The module is adapted from the separate WaterSteer project and is
its own product within PumpSteer. Internal names are deliberately unchanged:
Python modules (`hot_water/`), entity IDs and unique IDs (`pumpsteer_dhw_*`),
configuration keys (`hot_water_*`), storage keys and WebSocket commands
(`pumpsteer/hot_water/*`), so automations, history and learning data are kept.

### Why the main menu is PumpSteer | WaterSteer | Settings

**Decision:** The panel's main menu is **PumpSteer | WaterSteer | Settings**,
with Settings always right-most. Settings has three sub-tabs: **Sensors &
Connections**, **WaterSteer** and **Debug** (WaterSteer added 2026-12-17, see
"Why WaterSteer has its own settings form"). The complete Debug view,
including PumpSteer and WaterSteer diagnostics and the JSON export, lives
under Settings → Debug.

**Reason:** Configuration and troubleshooting are secondary to the two
products and belong together. Permissions are unchanged: Sensors &
Connections and its WebSocket actions remain administrator-only, Debug remains
available to every panel user, and a non-administrator opening Settings lands
on Debug without gaining administrative rights. WaterSteer is shown to
non-administrators only when it is enabled. The internal view keys
(`sources`, `debug`, `hot_water`) are unchanged; Settings → WaterSteer uses
the new administrator-only key `hot_water_settings`.

### Why WaterSteer has its own settings form (2026-12-17)

**Decision:** WaterSteer's six options (`hot_water_enabled`,
`hot_water_control_mode`, `hot_water_temperature_entity`,
`hot_water_production_entity`, `hot_water_production_change_driven`,
`hot_water_hygiene_entity`) are edited under **Settings → WaterSteer** and
saved with their own administrator-only WebSocket commands
`pumpsteer/hot_water/config/get` and `pumpsteer/hot_water/config/save`.
`pumpsteer/config/save` now accepts only PumpSteer's own fields. The
WaterSteer main tab shows status, plan and history for the *saved*
configuration and, for administrators, a link to its settings. Each form has
its own Save and Cancel; saving or cancelling one form never changes unsaved
edits in the other, and a save result is shown only in the form that was
saved. Drafts are still kept across tabs and per integration instance.

**Concurrent saves:** Separate field sets are not enough on their own, so
every writer does an atomic read-check-write:

- Both panel save commands are synchronous `@callback` handlers. Reading the
  current options, comparing them with the form's `expected` values,
  validating and writing `{**entry.options, **own_fields}` happen in one
  event-loop step, so no other save can interleave. A stale form gets a
  conflict answer and nothing is written. No extra lock is needed.
- The built-in Home Assistant options dialog remembers the values it showed.
  On submit, a field the user did not touch keeps the value saved elsewhere
  meanwhile, a field changed only in the dialog is taken from the dialog, and
  a field changed in both places stops the save with the error
  `concurrent_change` and re-shows the current values. Options the dialog
  does not show (for example WaterSteer fields of a disabled module, or
  future options) are kept instead of being dropped. Without concurrent
  changes the stored result is exactly what the dialog stored before.
  The comparison always includes WaterSteer's fields, so fields that appear
  after enabling WaterSteer (or that the panel hides by disabling it) are
  never mistaken for a conflict, and the same change made in both places is
  not a conflict either.
- Home Assistant's options flow has no suspension point between the step
  that compares and returns the result and `async_update_entry`
  (`_async_handle_step` → `OptionsFlowManager.async_finish_flow`, checked
  against the Home Assistant source on 2026-12-17), and the step itself has
  no `await`, so the check and the write are also atomic there.

**Reason:** The owner approved one pull request per stage, stage 1 being
separate WaterSteer settings (PR #317). Separate forms make each product's
settings easier to find, and the atomic check keeps panel saves, WaterSteer
saves and the options dialog from silently overwriting each other.

### Why settings are edited freely and validated on save

**Decision:** Every settings form in the panel (PumpSteer and WaterSteer)
follows three rules: validate on save, edit freely, and never rebuild a form
while the user works in it.

- Edits live in a draft that is separate from the saved configuration. Empty
  and partial values are allowed while typing; numbers accept both `2.5` and
  the Swedish `2,5`.
- An unsaved value is not judged while it is edited ("Changed – checked when
  you save"). Save checks every field, marks each invalid field, moves focus
  to the first one and sends nothing. The backend keeps all authoritative
  validation; its field errors are shown the same way. Cancel restores the
  last saved values.
- Operating warnings for saved values (for example an unavailable sensor) are
  still shown; only validation of input in progress is deferred.
- Sensor fields are searchable pickers: search on friendly name or
  `entity_id`, type or paste a full `entity_id`, clear optional fields, and
  use the keyboard. Suggestions are filtered by domain, unit and sensor type.
  A configured sensor that is missing or unavailable is shown as-is and is
  never cleared or replaced automatically.
- Home Assistant state updates patch status badges and previews in place.
  They never overwrite a draft, move focus or caret, or close an open
  suggestion list. Drafts survive switching between Settings, Debug and
  WaterSteer, and are kept per integration instance.

**Reason:** Field testing showed that immediate validation and full
re-renders made the forms hard to use (an error appeared as soon as a weight
was cleared, and sensors could only be picked from a fixed list).

### Why weights are explained with a live, read-only preview

**Decision:** Weighted indoor sensors show a plain-language explanation
("a weight of 1 and 3 gives 25% and 75%; weights need not add up to 100"),
how weights are shared out again when a sensor has no valid reading, and a
preview of configured weights, effective shares and the calculated
temperature. The preview runs in the browser from the unsaved draft and never
reaches the controller; control uses the saved settings until they are saved.
A weighted outdoor temperature is a separate proposal that needs its own
analysis and approval.

### Why the panel follows Home Assistant's light and dark themes

**Decision:** The whole panel, including WaterSteer, Settings, Debug, pickers,
dialogs and every chart, uses Home Assistant's theme variables
(`--primary-text-color`, `--card-background-color`, `--success-color`,
`--warning-color`, `--error-color`, `--info-color`, …) instead of fixed light
or dark colors. Semantic colors (cheap/expensive price, braking, preheating,
warnings, status) map to panel variables (`--ps-ok`, `--ps-warn`, …) that
resolve to those theme variables. The panel reads `hass.themes.darkMode` and
sets `data-theme` on its host; in light mode semantic text colors are mixed
toward the theme's text color for contrast. Theme changes apply without a
reload and without touching unsaved edits. Information is never carried by
color alone: charts keep legends and labels, and status rows keep text and
symbols (✓, ⚠, ✕).

**Reason:** Users run PumpSteer in light, dark and custom themes; hardcoded
colors gave poor contrast in light mode and ignored user themes.

**Per-panel theme choice (2026-12-17):** A discreet theme button at the top
right of the shared panel header offers *Auto – follows Home Assistant*
(default), *Light* and *Dark*. The choice covers the whole panel (all tabs,
Settings, Debug, pickers, dialogs and charts), applies immediately without a
reload and never rebuilds forms, so unsaved edits, open dialogs and focus are
kept. It is stored per browser in `localStorage` under `pumpsteer.theme` and
does not change Home Assistant's theme, other dashboards or other users. The
existing theme support is reused: *Auto* uses Home Assistant's variables as
before; when the chosen mode differs from Home Assistant's, the panel sets
`data-theme-override` and maps its `--ps-*` variables to Home Assistant's
default light or dark base palette, so there is still only one UI set. An
unknown stored value falls back to *Auto*.

**Reason:** Some users want PumpSteer in a different mode than the rest of
Home Assistant (for example a light panel on a wall tablet with a dark HA
theme) without changing their global theme.


## WaterSteer safety information and adaptive learning

### Why WaterSteer shows safety information without a confirmation step (2026-12-19)

**Decision:** For 2.4.0, WaterSteer's safety and responsibility information
is shown as static text in Swedish and English: a card on the WaterSteer tab
and above the form in Settings → WaterSteer, and the same message in the
README and the [WaterSteer guide](WATERSTEER). It states that WaterSteer is
experimental, that faults in software, hardware, sensors, communication and
external automations can cause unexpected operating conditions, that users
must check temperature, heat pump and control equipment regularly, that it
does not replace the heat pump's safety functions, hygiene program or the
manufacturer's instructions, that it is used at the user's own risk and is
not an independent safety system, and that Ghost Mode (advisory mode) does no
physical control itself while external automations can still act on its
signals.

No confirmation dialog, storage key or mandatory activation step is added
before 2.4.0; that is a later development stage. The text does not replace
any safety logic. "Ghost Mode" is the user-facing name for the existing
advisory mode (`advisory`); no new mode or setting is introduced.

**Reason:** Owner request for the 2.4.0 documentation review, during the
feature freeze on `develop`.

### WaterSteer adaptive learning principles (2026-12-19)

**Decision:** WaterSteer must keep adapting to the household's current
conditions. Its models must never be locked permanently to historical
consumption patterns. These principles govern future learning work:

1. Newer relevant observations gradually get more weight than older ones.
2. Temporary deviations do not immediately change the whole model.
3. Persistent changes in household behavior are identified and change the
   usage profile.
4. Model confidence can decrease when new observations no longer match what
   was learned.
5. High confidence never means that learning stops.
6. Users normally do not need to reset learning manually when household
   habits change.
7. Thermal properties and usage patterns are handled separately, because
   they can change at different rates.
8. The absence of detected hot water draws does not automatically mean that
   the model performs badly.
9. The absence of detected draws is not proof that no hot water is used.
10. The model must work for different household types and must not be
    hard-coded for the developer's own installation.

**Field-test background:** the developer's household is two adults. Normal
showers with efficient shower heads cause very small temperature changes at
the tank's upper probe; larger draws, such as a bath, are clearly visible.
This is not necessarily representative of other households, so draw
detection sensitivity must not be changed based on this installation alone.

**Status in 2.4.0 (reviewed against `develop`, no learning logic changed):**

| # | Status | What the code does today |
|---|---|---|
| 1 | Partly | Hard rolling windows instead of gradual weighting: thermal samples older than 72 h and usage samples older than 42 days are dropped. Inside a window all observations weigh the same. |
| 2 | Partly | Passive loss uses a duration-weighted median of whole cooling runs, heating rate a median, and usage probabilities are shares of observed days per hour and day type, so a single unusual run or day has limited effect. |
| 3 | Partly | Persistent changes take over only as old data leaves the window (days for thermal, up to 42 days for usage). There is no explicit change detection. |
| 4 | Partly | Thermal loss confidence is reduced by a leave-one-out validation of cooling runs and falls when runs leave the 72 h window. Heating confidence counts recent segments only. Usage confidence only measures observed days and never falls on a mismatch. |
| 5 | Supported | Observations are added every cycle while WaterSteer runs; no confidence level stops learning. |
| 6 | Largely | No manual reset exists or is needed; the rolling windows replace old data. Changing the tank sensor starts learning over. |
| 7 | Supported | Thermal and usage models are separate classes with separate storage keys and windows. |
| 8 | Supported | Usage confidence is based on observed days, not on detected draws, so few draws do not lower it. |
| 9 | Not yet | Hours without detected draws lower the predicted demand probability. Safety guards (comfort minimum, shadow veto, hold limits) do not depend on usage learning. |
| 10 | Partly | No installation-specific entities or values are hard-coded; detection thresholds (for example a 1.5 °C drop at 3 °C/h) are generic fixed constants and have not been validated across household types. |

Everything marked *Partly* or *Not yet* is future development and needs its
own analysis, approval and pull request. Learning must stay explainable from
its inputs; these principles do not introduce black-box or machine-learning
control.

**Reason:** Owner decision for the 2.4.0 documentation review, based on the
real field test.

## WaterSteer settings, limits, feedback and notifications

### Approved plan for the next stages (2026-12-17)

**Decision:** The work from the analysis of separate WaterSteer settings is
done as one pull request per stage against `develop`:

1. Separate WaterSteer settings (PR #317, see "Why WaterSteer has its own
   settings form").
2. Configurable temperature limits as optional options read through the
   shared threshold function. Ranges: absolute minimum 40–50 °C, comfort
   42–55 °C, normal 45–60 °C, precharge 47–65 °C; defaults 40/45/50/55 °C;
   at least 2 °C between consecutive limits. The ranges are verified against
   the code before implementation. The existing fail-open
   `invalid_threshold_configuration` is kept: invalid settings are stopped at
   save, invalid stored values prevent economic blocking with clear
   diagnostics, and there is no automatic fallback to defaults.
3. Optional read-only physical feedback entities per signal.
4. Passive monitoring that only observes and reports and never changes
   decisions, plus `binary_sensor.pumpsteer_dhw_deviation`
   (`device_class: problem`) built from the same monitoring result, with no
   parallel logic. Requirements: block-stuck after 2 min; blocked below the
   absolute minimum immediately with valid readings; a below-minimum
   deviation even without feedback; hygiene active with an external block;
   fallback active after 5 min; unexpectedly fast temperature loss, missing
   production, missing prices and reached learning threshold (info); real
   deviations are told apart from normal consumption and legitimate manual
   control; an expired request never causes a remaining external block to be
   ignored; critical verified deviations are not hidden during startup
   verification; a Home Assistant switch state is never treated as definitive
   proof of the physical state.
5. Individually configurable notifications per event, off by default, with
   in-memory deduplication and recovery messages; notification IDs and
   deduplication are kept per integration instance.

**Reason:** Owner decisions on the analysis (v2), 2026-12-17. No active
physical control is added by these stages; advisory mode stays the default.

## Branch Strategy

### Why development goes through a `develop` branch (2026-12-17)

**Decision:** `develop` is the integration branch for ongoing PumpSteer and
WaterSteer development. It was created from `main` at `61a1f24`, and PR #314
(`feat/optional-hot-water-optimization`) was merged into it with a merge
commit (`151c9c0`).

- New work starts on a short-lived feature branch from the current `develop`
  (for example `feat/watersteer-settings`) and is proposed as a small pull
  request against `develop`.
- Pull requests into `develop` are merged with a merge commit, so the history
  of each development step is preserved. No force-push and no rewriting of
  shared history.
- `main` only changes through a separate pull request from `develop`, with its
  own explicit approval from the owner and the `main` ruleset (required
  `check (3.12/3.13/3.14)` checks and resolved review threads).
- Existing development branches are kept; nothing is deleted as part of a
  branch-strategy change.
- Releases are never created automatically. A tag and a GitHub release are
  created and published manually by the owner; the `release` job in `ci.yml`
  only runs when a release is published. Merging into `develop` does not tag
  or publish anything.
- Learning data and storage keys are unaffected by branch changes.

**Reason:** PR #314 grew to 37 commits and 74 files, which made review and
approval hard to follow. Smaller pull requests against `develop` keep each
step reviewable while `main` stays the stable line that HACS users install.

**CI note:** `test.yml` (ruff, pytest on Python 3.12–3.14, frontend checks)
runs on every pull request and on push to `main` and `develop` (added in
PR #318), so the full suite also runs after each merge into `develop`.
`ci.yml` runs on push to `main` and `develop`, and on pull requests against
`main` only. Hassfest and HACS validation run on every push and pull request.
No workflow creates tags or releases on push.
