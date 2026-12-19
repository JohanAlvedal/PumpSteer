---
layout: default
title: WaterSteer (hot water)
nav_order: 4.5
---

# 💧 WaterSteer – optional hot water optimization
{: .no_toc }

<details open markdown="block">
  <summary>Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

WaterSteer is PumpSteer's **optional and experimental** domestic hot water
(DHW) planner. It is off by default. When enabled, it learns how your tank
cools and heats, learns when hot water is usually used, reads the same
electricity prices as PumpSteer and publishes **advisory** signals that say
when hot water production could wait for a cheaper period or should be
allowed.

WaterSteer runs separately from PumpSteer's house heating. It never reads or
changes the house PI controller, its brake/preheat logic, the house thermal
model or the Ohmigo/Generic Output path.

This page describes what is implemented in the current release. Planned work
is listed separately under [What is not included yet](#what-is-not-included-yet).

## Safety and responsibility

{: .warning }
**WaterSteer is an experimental hot water optimization feature.**
Faults in software, hardware, temperature sensors, communication and external
automations can cause unexpected operating conditions. Check the hot water
temperature, the heat pump's operation and any connected control equipment
regularly. WaterSteer does not replace the heat pump's own safety functions,
hygiene program or the manufacturer's operating and safety instructions. You
use the feature at your own risk, and it must not be regarded as an
independent safety system.
**Ghost Mode (advisory mode)** means that WaterSteer does not perform any
physical control itself. External Home Assistant automations can still act on
its advisory signals and thereby affect the heat pump physically.

{: .warning }
**Säkerhet och ansvar (svenska).**
WaterSteer är en experimentell funktion för varmvattenoptimering. Fel i
mjukvara, hårdvara, temperaturgivare, kommunikation och externa automationer
kan orsaka oväntade driftförhållanden. Kontrollera regelbundet
varmvattentemperaturen, värmepumpens funktion och ansluten styrutrustning.
WaterSteer ersätter inte värmepumpens ordinarie säkerhetsfunktioner,
hygienprogram eller tillverkarens drift- och säkerhetsanvisningar. Funktionen
används på eget ansvar och får inte betraktas som ett självständigt
säkerhetssystem.
**Ghost Mode (rådgivande läge)** innebär att WaterSteer inte själv utför
fysisk styrning. Externa Home Assistant-automationer kan dock agera på de
rådgivande signalerna och därmed påverka värmepumpen fysiskt.

The same information is shown in the PumpSteer panel on the **WaterSteer** tab
and under **Settings → WaterSteer**. It is information only: it adds no
confirmation step, and it does not replace the safety logic described below.

Nothing on this page is a guarantee of safe physical operation, and nothing
here is an instruction for electrical installation. Requirements such as "use an
independent watchdog" describe what a safe setup must achieve, not how to wire
it. Any electrical work on a heat pump, water heater, relay or contactor must
be designed and carried out by a qualified person according to local
regulations and the manufacturer's instructions.

## Ghost Mode: advisory control only

In this release WaterSteer always runs in advisory mode, here called
**Ghost Mode**. The panel and the entity attributes call it *advisory*
(`advisory_only: true`). WaterSteer makes no service calls to a heat pump,
relay, switch or water heater. It only publishes entities.

It helps to keep four different things apart:

| Term | What it means | Where you see it |
|---|---|---|
| **Decision** | WaterSteer's final, safety-reviewed result for one 30-second cycle (for example *hold*, *normal*, *heat*). | `sensor.pumpsteer_dhw_status` (`reason`, `decision_stage`), Settings → Debug |
| **Control request** | The advisory signal derived from that decision, valid for 90 seconds. | `binary_sensor.pumpsteer_dhw_block_requested`, `…_extra_requested`, `…_heating_requested` (`valid_until`) |
| **Physical command** | A service call that actually switches something. WaterSteer never sends one. Only your own automation can. | Your automation's trace |
| **Observed production** | What the heat pump or heater is actually doing, measured by the optional production signal. | `production_active` attribute, WaterSteer History chart |

A request that is **on** does not prove that anything changed physically
(`physical_state_confirmed: false`). Observed production is the only feedback
WaterSteer has, and only when you configure a production signal.

### Responsibility of external automations

If you connect a request to real hardware with your own automation, that
automation and its wiring are your responsibility. It must:

- act only on a **valid** request: treat `unavailable`, `unknown` and an
  expired request as **off** for block and extra hot water (and as **on** for
  the direct heating request, see below);
- give the heat pump's hygiene (legionella) program and manual control
  priority;
- use an independent physical timeout or watchdog. A Home Assistant
  automation cannot release a relay if Home Assistant itself stops;
- never assume that the heat pump really stopped or started because the
  request changed;
- handle an entity that is **removed, missing or unavailable**. WaterSteer
  removes its entities when it is disabled, and removes
  `binary_sensor.pumpsteer_dhw_heating_requested` when you leave *Direct
  ON/OFF control*. The automation, and the equipment it controls, must then
  return to a safe state by itself. Removing an entity does **not** guarantee
  that an external automation or physical equipment goes back to the right
  state: a relay or switch keeps its last position until something changes it.
  Check and adjust your automations before you change control mode or disable
  WaterSteer.

### Validity of a control request

Each request is valid for **90 seconds** (three 30-second update intervals).
`decision_timestamp` and `valid_until` are attributes on the request
entities. If no new decision arrives in time, the request expires and the
entity publishes **off** (for the direct heating request: **on**). Unloading,
reloading or disabling WaterSteer revokes the request before its entities are
removed. This timer runs inside Home Assistant and is not a physical
watchdog.

## Getting started

1. Open the PumpSteer sidebar panel (enable it under **Settings → Devices &
   services → PumpSteer → Configure → Show PumpSteer panel in the sidebar**
   if it is hidden).
2. Go to **Settings → WaterSteer** (administrators only).
3. Turn on **Enable WaterSteer**, select the tank temperature sensor (°C) and,
   if available, a production signal and a hygiene-program signal.
4. Click **Save settings**. **Discard changes** restores the saved values.

The same six options are also available in Home Assistant's own
**Configure** dialog. Enabling, disabling or changing WaterSteer's sensors or
control mode restarts only the WaterSteer module; house heating keeps
running.

**Recommended first run:** leave all WaterSteer requests disconnected from
physical outputs for at least a few days. Compare the tank readings with the
heat pump, and watch the decision reason, learning progress, confidence and
the plan and history charts.

## Settings

| Setting | Key | Default | Notes |
|---|---|---|---|
| Enable WaterSteer | `hot_water_enabled` | Off | Starts or stops the module. |
| Control mode | `hot_water_control_mode` | *Heat pump – block only* | See [Control modes](#control-modes). |
| Hot water temperature | `hot_water_temperature_entity` | None | A `sensor` in °C. Without a valid tank sensor WaterSteer never requests blocking. |
| Hot water production (optional) | `hot_water_production_entity` | None | `binary_sensor`, `switch` or `input_boolean` (on = producing), or a power `sensor` in W or kW (above 50 W = producing). |
| Production signal reports only on change | `hot_water_production_change_driven` | Off | Off: the signal must report at least every two hours. On: an unchanged value is accepted without an age limit; only turn on if the source reliably becomes unavailable when communication fails. |
| Hygiene program (optional protection signal) | `hot_water_hygiene_entity` | None | `binary_sensor`, `switch` or `input_boolean` that is on while the heat pump's hygiene program runs. |

Sensor fields are searchable pickers. You can also type or paste a full
`entity_id`. A configured sensor that is missing or unavailable is shown as
it is and is never cleared automatically. Values are validated when you save;
invalid fields are marked and nothing is saved.

### Temperature limits in this release

The tank limits are **fixed** in this release and cannot be changed from the
panel, the options dialog or `settings.py`:

| Limit | Value | Used for |
|---|---|---|
| Absolute minimum | 40 °C | At or below: heating is requested immediately and latched until the comfort minimum is reached again. |
| Comfort minimum | 45 °C | Below: blocking is never requested. |
| Normal target | 50 °C | Normal operating level. |
| Precharge target | 55 °C | Target for a planned precharge before an expensive period. |

These limits refer to the reading of *your* tank sensor, which depends on
where the probe sits. They guide optimization only and do not establish tank
hygiene. Configurable limits are planned for a later release.

## Control modes

| Mode | Published signals | Use |
|---|---|---|
| **Heat pump – block only** (default) | `binary_sensor.pumpsteer_dhw_block_requested`; `…_extra_requested` only for safety recovery (critical or comfort recovery the heat pump does not start on its own). | Heat pumps where an automation can temporarily block DHW production. |
| **Heat pump – block and extra hot water** | As above, plus extra hot water for planned cheap charges that the heat pump does not start within its learned start delay. | ⚠ On many heat pumps extra hot water engages the immersion heater, which can cost more than it saves. |
| **Direct ON/OFF control** | `binary_sensor.pumpsteer_dhw_heating_requested` (created only in this mode). Block and extra are always off. | Plain electric water heaters without their own smart control. |

**Direct ON/OFF control:** the heating request's safe state is **on**. Every
fallback, expiry, reload, error, guard and hold limit requests heating so
that the heater's own thermostat decides. Automations must treat
`unavailable` and `unknown` as **on**, and so must the installation as a whole:
the heater needs a way to get power when Home Assistant or the automation
stops, for example an independent watchdog that falls back to on. How that is
achieved electrically is outside PumpSteer and must be designed by a qualified
person. The heater's thermostat, overheating protection and hygiene functions
must stay in charge. Prefer the heater's power sensor as
production signal: a charge then ends at its target, after 3 hours, or after
15 minutes of zero power. A missing temperature rise alone is never taken as
proof that the thermostat has switched off.

Changing the mode restarts WaterSteer. Learning data is kept.

## Entities

| Entity | Meaning |
|---|---|
| `binary_sensor.pumpsteer_dhw_block_requested` | **On** = the final decision requests a block. **Off** = normal production allowed. Advisory. |
| `binary_sensor.pumpsteer_dhw_extra_requested` | Suggestion to request extra hot water. Advisory. |
| `binary_sensor.pumpsteer_dhw_heating_requested` | Direct ON/OFF mode only. Safe state **on**. |
| `binary_sensor.pumpsteer_dhw_safety` | Problem sensor; attribute `warnings`. |
| `sensor.pumpsteer_dhw_temperature` | Validated tank temperature. |
| `sensor.pumpsteer_dhw_status` | Status (`allowing`, `holding`, `heating`, `preheating`, `protecting`, `learning`, `fallback`, `off`) with `reason`, `explanation`, `next_charge`, `price_plan_status`, `price_reason`, `price_plan_reason`, `learning_status`, `hygiene_status`, `control_mode`, `decision_stage`, `production_active`. |
| `sensor.pumpsteer_dhw_remaining` | Estimated minutes until the comfort minimum (`basis: estimated`). |
| `sensor.pumpsteer_dhw_confidence` | Thermal model confidence in % (see below). |

Entities exist only while WaterSteer is enabled. Entity IDs, configuration
keys and storage keys use the internal names `pumpsteer_dhw_*` and
`hot_water_*`, which are kept for compatibility.

## Hot water plan and history

The **WaterSteer** tab shows the current status and two charts for the
*saved* configuration:

- **WaterSteer Plan** (6/12/24 h): validated prices, the four temperature
  limits, the current request, the suggested heating window and, once
  confidence reaches 50 %, a simulated tank forecast with and without
  optimization.
- **WaterSteer History** (12/24/48 h): measured tank temperature, production,
  hygiene program and past advisory requests, from Home Assistant's
  history.

Forecasts, windows and "without optimization" curves are **simulations** that
use the planner's own assumptions. They are not measured savings and not
proof of safe physical operation.

### Favorable price window versus an actual decision

The price planner looks for a cheap window before the tank would need heat
(`next_charge`, `price_plan_reason`). Finding a favorable window is **not** a
decision to block or heat. The final decision also passes the horizon
optimizer, the shadow simulation (which vetoes a hold that would breach the
comfort minimum), the sensor, price, hygiene and production checks, the
10-minute startup verification and the safety supervisor. The chart can
therefore show a cheap window while the published request still says
*normal production allowed*. `decision_stage` and Settings → Debug show
which step decided.

The opposite also happens. In real field testing, the plan showed a favorable
charging window while WaterSteer kept requesting a block, because the hot
water temperature was still high enough to wait. This is not automatically a
fault in the control logic: the chart shows a **planning opportunity**, and
the final control request is decided separately from the current
temperature, the limits, the forecast and the safety checks.

## Learning

WaterSteer has two separate learned models, stored separately. Learning
continues for as long as WaterSteer runs; high confidence does not stop it.

### Thermal learning (heat loss and heating rate)

- **Heat loss** is learned from uninterrupted passive cooling runs of at least
  60 minutes, using a weighted median. With enough temperature spread a
  Newton cooling model (loss proportional to tank minus room temperature) is
  used.
- **Heating rate** is learned from temperature rises while heating.
- Only the last **72 hours** of tank samples are kept, so the thermal model
  follows changes such as a new probe position or a new insulation level
  within a few days.

### Usage learning (consumption pattern)

- Draws are inferred from fast temperature drops (at least 1.5 °C at 3 °C/h
  or more) and from recoveries that start earlier than passive cooling
  explains.
- Usage is learned per hour and per day type (weekday / weekend) over a
  rolling **42-day** window.
- Small draws, for example short showers with efficient shower heads, may
  move the upper tank probe so little that they are not detected. A day with
  no detected draws is therefore not proof that no hot water was used.

### Model confidence is not forecast accuracy

`sensor.pumpsteer_dhw_confidence` is the **thermal loss model confidence**:
how much passive cooling data exists (24 hours and 4 runs for 100 %),
reduced when the learned loss does not predict held-out cooling runs over
6 hours. Its attribute `meaning` says it explicitly: *model confidence, not
measured forecast accuracy*. `usage_confidence` is the share of required
observed days (15 weekdays, 6 weekend days), not a measure of how well usage
is predicted. Optimization starts at 50 % thermal confidence; until then
WaterSteer allows normal production and shows *Learning*.

## Missing, old or unavailable data

WaterSteer **fails open**: when in doubt it allows normal production.

| Situation | Result |
|---|---|
| Tank sensor missing, `unavailable`, `restored`, not °C, outside 0–95 °C | No blocking (`fail_open_missing_temperature` / `invalid_temperature`). |
| Tank value has not changed for more than 2 hours, or not reported for 2 hours | No blocking until a new temperature change is seen. Repeated reports of the same value alone do not renew eligibility. |
| Current-day price list incomplete or invalid | No blocking (`invalid_price_data`). |
| Thermal confidence below 50 % | No blocking (`insufficient_confidence`). |
| Configured production signal unavailable, stale (periodic mode) or invalid | No blocking (`production_signal_unavailable`). |
| Heat pump already producing (heat pump modes) | A running cycle is never interrupted (`production_active`). |
| Configured hygiene signal on, unavailable, stale (no report for 2 hours) or invalid | No blocking (`hygiene_program_active` / `hygiene_signal_unavailable`). |
| Internal error or corrupt stored safety state | No blocking; a lockout applies after corrupt state. |

In direct ON/OFF mode the same situations request heating (safe state on).

## Safety limits and maximum blocking time

- A block request is never made below the comfort minimum (45 °C).
- At or below the absolute minimum (40 °C) heating is requested and latched
  until the comfort minimum is reached. A comfort recovery that shows no
  temperature rise within 45 minutes is escalated to critical recovery.
- Continuous blocking is limited to **12 hours**, and the time spent below
  the normal target while blocked is limited separately (also 12 hours).
  After either limit a 60-minute recovery lockout follows.
- No hold is requested during the first 10 minutes after WaterSteer starts.
- A shadow simulation vetoes a hold that is predicted to breach the comfort
  minimum.

These limits are software limits inside Home Assistant. They do not replace
a physical watchdog.

## Hygiene program: status and limitations

WaterSteer does not run, schedule or detect a hygiene (legionella) program
by itself. You can select a signal that is on while the heat pump's program
runs:

- **Active**: blocking is stopped.
- **Unknown** (unavailable, invalid, restored or no report for 2 hours):
  blocking is stopped.
- **Inactive**: blocking is allowed.
- **No signal selected**: status *unverified*. Blocking **is** still possible,
  but WaterSteer cannot confirm that the hygiene program is not running.
  Do not treat the advisory request as safe physical control without an
  independently verified hygiene override.

Known limitation: a hygiene signal that only reports when it changes is
treated as *unknown* after two hours without a report, which stops blocking.
A signal that reports regularly avoids this.

## Restart, disabling and re-enabling

- **Home Assistant restart or reload:** learning and safety state are
  restored. A critical-recovery latch survives the restart. An active charge
  is never resumed, an active hold is not resumed and a one-hour hold
  lockout applies, and the first 10 minutes request no hold. State is saved
  at least every 15 minutes and on unload.
- **Disabling WaterSteer:** requests are revoked and the WaterSteer entities
  are removed. Stored learning stays on disk. House heating is unaffected.
- **Re-enabling with the same tank sensor:** learning is restored, limited to
  what is still inside the 72-hour (thermal) and 42-day (usage) windows.
- **Changing the tank sensor:** learning starts over for the new sensor, and
  a 12-hour hold lockout applies when older stored data existed.
- **Leaving direct ON/OFF mode** removes the heating request entity, so an
  automation cannot be left reading an orphaned unavailable signal. Your
  automation must handle the missing entity (see
  [Responsibility of external automations](#responsibility-of-external-automations)).

## Troubleshooting

See [Troubleshooting → Hot water is not optimising](TROUBLESHOOTING#hot-water-is-not-optimising).
**Settings → Debug** shows the published decision, the stage that decided
it and why optimization is paused. **Download debug data** exports the same
information as JSON without entity IDs.

## What is not included yet

The following items are planned and **not implemented** in this release:

- configurable temperature limits;
- read-only physical feedback entities per signal;
- passive deviation monitoring (for example a block that is still active
  after the request ended) and `binary_sensor.pumpsteer_dhw_deviation`;
- per-event WaterSteer notifications;
- active (non-advisory) physical control;
- coordination between house preheating and hot water precharging;
- the adaptive learning principles in [Design Decisions](DECISIONS#watersteer-adaptive-learning-principles-2026-12-19)
  beyond what is described under [Learning](#learning).

WaterSteer has been verified with automated tests and in simulated test
environments, and is in advisory field testing on the developer's own
Home Assistant installation. Measured savings, forecast accuracy and safe physical
operation have not been established.

The reused calculation code and its GPL-3.0 provenance are documented in
[`hot_water/NOTICE.md`](https://github.com/JohanAlvedal/PumpSteer/blob/main/custom_components/pumpsteer/hot_water/NOTICE.md).
