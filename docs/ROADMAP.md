---
layout: default
title: Roadmap
nav_order: 10
---

# 🗺 Roadmap
{: .no_toc }

<details open markdown="block">
  <summary>Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## Current release line: 2.4.0 (planned)

PumpSteer 2.4.0 is planned for 20 December 2026. It collects the 2.3.1 beta
work: guided panel settings, weighted indoor sensors, a backup outdoor sensor,
the weather entity as outdoor source, diagnostics with JSON export, light/dark
theme support and the optional, experimental WaterSteer hot water planner in
advisory mode (Ghost Mode). The control core is unchanged in principle.

See the [Changelog](CHANGELOG) for release-by-release details.

### Planned for 2.4.0

- ✅ Guided settings in the sidebar panel with validation on save, searchable sensor pickers and drafts
- ✅ Up to three weighted indoor sensors; optional backup outdoor sensor
- ✅ Outdoor temperature from own sensors, a weather entity or a weighted combination
- ✅ Settings → Debug with PumpSteer and WaterSteer diagnostics and JSON export
- ✅ Light/dark theme support and a per-panel theme choice
- ✅ WaterSteer (optional, experimental, advisory only): plan and history charts, control modes including direct ON/OFF for electric water heaters, separate settings form, safety information
- ✅ Hourly weather reuse across control and Thermal Outlook; thermal confidence and Relay Guard fixes

### Delivered in 2.3.x

- ✅ Optional sidebar panel: live status, 24 h price plan with expected action per slot, mode explanation, comfort history and settings with help texts
- ✅ `sensor.pumpsteer_estimated_savings` (beta, observational only)
- ✅ `price_offset_c`, `price_reference` and `price_plan` diagnostics on `sensor.pumpsteer`

### Delivered in 2.2.x

- ✅ Pre-brake respects the same comfort floor as active price braking
- ✅ Short price dips are bridged only within the bridge window, which scales with Brake Ramp Time (house inertia)
- ✅ Explicit `brake_hold` operating mode and bridge transition logging
- ✅ ThermalOutlook gates preheat when available, with cold-forecast fallback
- ✅ `preheat_strength` scales the preheat boost
- ✅ Saving-level-based thermal headroom with tapered preheat near the ceiling
- ✅ ThermalModel fits `k` after a completed brake phase when at least 20 valid samples exist
- ✅ Fitted ThermalModel state is restored across Home Assistant restarts
- ✅ DST-safe electricity price slot indexing
- ✅ Optional Ohmigo Relay Guard with bounded retries and state verification
- ✅ Braking notifications include the exact current-slot price used by the control decision
- ✅ `current_price` and `current_price_unit` exposed for diagnostics
- ✅ Entity validation in setup/options flows for configured Home Assistant entities
- ✅ Preheat ramp advances from measured elapsed time (capped per update)
- ✅ ThermalOutlook preheat requires a coming temperature drop; `expected_drop_c` exposed
- ✅ Thermal learning validates predictions against real brake sessions before refitting
- ✅ Validated indoor/outdoor control inputs exposed as read-only sensors
- ✅ Change-only temperature sensors accepted after startup and reload
- ✅ Controller state (PI integral, brake/preheat ramps) survives restarts and short safe-mode outages

---

## 🔴 Active / Near-term

### 1. Keep comfort regulation active when price data is unavailable

Today, missing price data enters safe mode and passes through the real outdoor
temperature. Review whether PumpSteer can instead keep the normal PI comfort loop
running while disabling only price-dependent overlays.

The desired fail-safe principle is:

- missing indoor/outdoor temperature → safe passthrough
- missing price data → no price optimization, but comfort regulation can continue
- missing weather forecast → no forecast-based preheat; price-only pre-brake remains available

This change must remain explicit and easy to diagnose.

### 2. Review preheat → pre-brake transition

Verify how stored thermal reserve is handled when PumpSteer has preheated the house
and then enters the pre-brake window before the expensive period.

Goals:

- avoid unnecessary heat immediately before braking
- avoid throwing away useful thermal reserve
- keep the PI loop as the baseline comfort controller
- preserve the strict separation between forecast-driven preheat and price-only pre-brake

### 3. Validate ThermalModel in production

ThermalModel fitting and per-session validation are active (predicted vs actual drop,
prediction MAE, validated sessions, confidence), but the model does not control brake
depth.

Next validation steps:

- observe fitted `thermal_k` and prediction error over a full heating season
- expose predicted temperature drop for *planned* brakes, before they start
- expose a diagnostic `brake_safe` result

Only after production validation should ThermalModel be considered for bounded
assistance to brake depth.

### 4. Production validation of transitions

Continue observing complete real-world cycles:

`preheating → pre_braking → braking → brake_hold/ramp-out → normal`

Also verify Ohmigo Relay Guard behavior around reconnects and Home Assistant restarts.

### 5. Estimated Savings out of beta

Compare the estimate with real consumption on a few installations, decide on a better
default for `savings_kwh_per_c_hour`, and only then drop the beta label.

---

## 🟡 Planned

### WaterSteer follow-up (after 2.4.0)

Approved as one pull request per stage against `develop` (see
[Design Decisions](DECISIONS#approved-plan-for-the-next-stages-2026-12-17)).
None of these stages is started or implemented in 2.4.0:

- Stage 2: configurable temperature limits (40/45/50/55 °C stay the defaults).
- Stage 3: optional read-only physical feedback entities per signal.
- Stage 4: passive deviation monitoring and `binary_sensor.pumpsteer_dhw_deviation`.
- Stage 5: per-event notifications, off by default.
- A confirmation or activation step for WaterSteer's safety information.
- Adaptive learning along the [learning principles](DECISIONS#watersteer-adaptive-learning-principles-2026-12-19):
  gradual recency weighting, change detection, confidence that can fall on
  mismatch, and draw detection validated across household types.

Also still open:

- Validate tank forecasts, demand profiles and advisory requests against real
  installation history before claiming measured savings or physical safety.
- Design active DHW actuation separately, including legionella precedence,
  manual ownership, verified release and an independent physical watchdog.
- Consider bounded coordination between house preheating and optional hot water
  precharging only after each regulator is validated independently. Comfort
  recovery must always take priority over price optimization.

### Smarter price strategy

- Optional hybrid weighting between trailing history and today/tomorrow horizon
  (constants exist in `settings.py` but are not currently applied)
- Consider price spread and block structure, not only the absolute P80 boundary
- Make peak-filter minimum duration configurable if production data shows a need

### ThermalModel-assisted braking

After diagnostic validation:

- use predicted indoor drop to describe brake safety
- consider bounded brake-depth adjustment before the comfort floor is reached
- never allow the model to override the hard comfort floor
- keep the decision fully explainable from current inputs and fitted `k`

### Software-requested BYPASS on input loss (design only)

Pending hardware confirmation. Nothing below is implemented.

First establish whether the installed receiver already provides a verified safe
fallback. If a physical relay is needed instead, confirm its wiring, polarity,
failure position and feedback before choosing any command. `off` is not assumed
to mean safe bypass. GOS requires its own verified physical fallback contract.

The smallest conditional addition would reuse the existing entry runtime and
Relay Guard: inhibit active recovery and cancel/await pending recovery before
requesting the verified bypass action. Recovery must recheck inhibition before
each `turn_on`; already dispatched commands cannot be retracted. Request bypass
on the loss transition, using the existing targeted relay feedback to report
requested/confirmed/unknown status. Reactivation conditions must be agreed and
tested separately; a recovered numeric HA state alone is insufficient evidence.
No new polling, generic monitor or history is proposed. HA/communication failure
can prevent a software bypass command, so an independent physical failsafe remains
a hardware requirement.

### Configuration and UX improvements

- Align the summer threshold: the number entity starts at 17 °C, the controller
  fallback (`DEFAULT_SUMMER_THRESHOLD`) is 18 °C, and Thermal Outlook does not read the
  entity value. Unchanged in 2.4.0 by decision.
- Continue simplifying user-facing option labels and descriptions
- Keep advanced constants out of the normal UI unless they have a clear user benefit
- Improve diagnostics before adding new tuning controls

### Guided four-step onboarding (future)

Planned branch: `feat/guided-multi-step-onboarding`. This work is separate from
PR #314. Discover automatically, suggest intelligently, confirm explicitly.

1. **House heating:** Suggest indoor sensors, including the existing weighted
   sensor setup. Let the user choose a physical outdoor sensor or a compatible
   Home Assistant weather integration as the primary current-temperature
   source (the weather source already exists in 2.4.0); a physical sensor is not required. Offer a backup source and retain
   the existing fallback behavior. Validate values, units and freshness, and
   make source loss/recovery transitions safe for the controller. Reuse the
   selected weather integration for forecasts when supported. Suggest price
   sensors and avoid unnecessary required settings.
2. **Heat pump control (optional):** Suggest compatible Ohmigo and already
   supported output entities, or virtual-outdoor-temperature-only operation.
   Require explicit confirmation before selecting an output. Configuration
   must not activate physical hardware. The step can be skipped.
3. **Domestic hot water (optional):** Keep it off by default. Suggest a tank
   temperature sensor and optional production signal. Reuse the configured
   price data and explain the advisory request semantics. The step can be
   skipped.
4. **Summary and confirmation:** Show selected entities, enabled features,
   primary and backup outdoor sources, selected physical control, and any
   validation warnings. Allow users to return and revise choices before save.

Keep the existing GUI and frontend, configuration, entities and unique IDs.
Existing users must not be forced through onboarding again and can add physical
control or hot water later. Reuse the existing sensor suggestion and validation
functions. Do not change PI mathematics, the house thermal model or ordinary
`settings.py` behavior. Automatic discovery never silently selects an entity.

---

## 🟢 Future / Nice to Have

### Adaptive PI tuning (limited scope)

Semi-automatic Kp/Ki suggestions based on observed temperature response.
Suggestions must remain explainable, optional, and require user confirmation before
any parameter is changed. No automatic self-modification.

### Advanced forecast strategy

Multi-hour price + temperature optimization with smarter use of thermal reserve
across consecutive expensive periods, while retaining the existing PI-first state
machine.

### Precool improvements

Improve summer precooling lookahead and margins. Evaluate whether forecast duration,
cloud cover and wind materially improve decisions before adding complexity.

---

## ❌ Out of Scope (permanent)

- Machine-learning control loops
- Black-box decision systems
- Any behavior that cannot be explained from its inputs alone
- Cloud dependencies

---

## Design constraints (non-negotiable)

1. **PI is always the primary loop** — price and forecast are overlays only
2. **No double influence** — each signal affects the system exactly once
3. **Brake is bounded** — comfort floor always takes precedence
4. **Thresholds are stable within a day** — no mid-slot reclassification
5. **PI integral is frozen during braking** — preserves thermal context for ramp-out
6. **Pre-brake is price-only** — never gated on forecast
7. **Preheat-boost is forecast-gated** — only when forecast context supports it
8. **Optional hardware recovery stays outside the control loop** — Relay Guard must not alter PI, price or thermal decisions
