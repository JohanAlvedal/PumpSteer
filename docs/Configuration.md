---
layout: default
title: Configuration
nav_order: 3
---

# ⚙️ Configuration Reference
{: .no_toc }

<details open markdown="block">
  <summary>Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

PumpSteer has two layers of configuration:

- **HA interface** — sliders, switches, and options you set in Home Assistant. Number/switch changes are immediate; saved integration options are picked up by the integration, and changing the configured Relay Guard relay may trigger an integration reload.
- **`settings.py`** — advanced constants that require editing the source file and a full HA restart

---

## Setup (config flow)

These are set when you first add the integration. You can change them later via
**Settings → Devices & Services → PumpSteer → Configure**.

| Field | Required | Description |
|---|---|---|
| **Indoor temperature sensor** | ✅ | The sensor PumpSteer uses for current indoor temperature. Must be a `sensor` with `device_class: temperature`. |
| **Outdoor temperature sensor** | ✅ | The real outdoor temperature. PumpSteer manipulates this signal before sending it to the heat pump. |
| **Electricity price sensor** | ✅ | Today's hourly or 15-minute prices (e.g. Nordpool). PumpSteer accepts a `today` or `raw_today` list with plain numeric entries or objects containing `value` / `price`. |
| **Tomorrow price sensor** | ✅ | Tomorrow's prices for lookahead braking and preheat. Can be the same entity when it exposes `tomorrow` or `raw_tomorrow`. |
| **Weather entity** | Optional | A `weather` entity used for forecast-based preheat and precool. Leave empty to disable forecast features. |

### Backup Outdoor Sensor (Optional)

In **Configure** or the panel settings, you can optionally select a backup outdoor temperature sensor (`outdoor_temp_entity_2`). If the primary exists but is unavailable, a valid backup can satisfy the outdoor availability check when saving settings.

- **Single-sensor compatibility:** When no backup outdoor sensor is configured, PumpSteer uses the primary outdoor sensor directly and `outdoor_temperature` exposes no extra attributes.
- **Immediate failover and hysteresis failback:** If the primary outdoor sensor becomes unavailable, invalid, or rejected (e.g. `restored: true`), PumpSteer switches immediately to the backup sensor (when its unit is `°C` or unset). To prevent rapid flapping, PumpSteer requires two consecutive valid control cycles from the primary sensor before switching back.
- **Safety:** Safe Mode is entered if both outdoor sensors are unavailable, or if the active outdoor source switches mid-update or during an output write (even if both sensors report the same temperature).
- **Relay Guard:** The guard watches the outdoor sensor used for the current command and all configured indoor sensors. Standby outdoor reports do not interrupt the write. The controller evaluates failback on subsequent control cycles.
- **Attributes on `outdoor_temperature`:** When a backup sensor is configured, `outdoor_temperature` exposes `primary_sensor`, `backup_sensor`, `active_sensor`, and `using_backup`.

### Outdoor Temperature Source (Optional)

`outdoor_source_mode` selects where the outdoor temperature comes from. It is set in **Configure** or in the panel under Settings → Sensors & Connections.

- **Own sensors** (`sensor`, default): the primary/backup behavior above, unchanged. Installations without the option behave exactly as before.
- **Weather only** (`weather`): the current `temperature` attribute of the configured weather entity is used. The primary and backup outdoor sensors become an optional fallback with the same failover. Without a fallback, PumpSteer enters Safe Mode when weather data is missing.
- **Weighted combination** (`weighted`): the own sensors (primary or backup) and the weather temperature are combined with `outdoor_sensor_weight` and `outdoor_weather_weight` (0.1–100, default 1). A missing source is left out and the other gets 100 %.
- **Weather freshness and plausibility:** weather is ignored when unavailable, restored, reported more than 2 hours ago, outside −50…+50 °C or in an unsupported unit (°F is converted). After a weather outage, weather is used again after two consecutive valid control cycles when an own sensor is available.
- **Effect on control:** the selected value is the basis for the virtual temperature sent to the heat pump, so a systematic difference between weather and the house's own sensor shifts the heat pump curve. The panel preview shows that difference before saving. Learning data is not reset; a change of contributing sources only cancels an active thermal validation session.
- **Initial setup:** the setup dialog also offers the source mode. In *Weather only* the outdoor sensor may be left empty; the dialog text warns that PumpSteer then enters Safe Mode whenever weather data is missing.
- **Suggestion:** when a weather entity is selected and no own outdoor sensor is configured, the panel suggests using the weather temperature. Nothing changes until the user saves.
- **Attributes on `outdoor_temperature`:** in weather and weighted modes it exposes `outdoor_source_mode`, the primary/backup sensors, `weather_entity`, `weather_active`, `active_sources`, `configured_weights` and `effective_weights`.

### Weighted Indoor Sensors (Optional)

In **Configure**, you can optionally add up to two additional indoor temperature sensors (`indoor_temp_entity_2`, `indoor_temp_entity_3`) and assign relative weights (`indoor_temp_weight_1..3`, default `1`).

- **Single-sensor compatibility:** When only the primary indoor sensor is configured, PumpSteer uses it directly with weight `1.0`.
- **Automatic re-weighting:** When multiple indoor sensors are configured, PumpSteer calculates the weighted average over currently valid sensors. If one sensor becomes unavailable or invalid, its weight is automatically redistributed proportionally among the remaining active sensors. Safe mode is entered only if all configured indoor sensors are unavailable.
- **Mid-cycle mix changes:** If an indoor sensor drops out or recovers while a control update or output write is in progress, PumpSteer treats the changed sensor mix as an interrupted input and temporarily enters Safe Mode until the next control cycle.
- **Template attributes on `indoor_temperature`:** The existing `indoor_temperature` entity exposes `configured_sensors`, `active_sensors`, `configured_weights`, `effective_weights`, and `sensors` (each entry containing `entity_id`, `configured_weight`, `effective_weight`, and `active`), without duplicating individual sensor readings:

```jinja2
{% for s in state_attr('sensor.pumpsteer_indoor_temperature', 'sensors') or [] %}
  {{ state_attr(s.entity_id, 'friendly_name') or s.entity_id }}:
  {{ (s.effective_weight * 100) | round(0) }}%
  ({{ 'active' if s.active else 'unavailable' }})
{% endfor %}
```

Each price list must cover its complete local calendar day at a consistent interval,
including shorter or longer days at daylight saving time changes. Invalid entries
are not removed or filled in: an invalid today's list triggers safe mode, while an
invalid optional tomorrow's list is ignored and today's valid prices remain usable.
When entries include `start` / `end` timestamps, every entry must include
both fields. They must match their slot positions, be consecutive, and identify
the correct day and time zone. When both `today` and `raw_today` (or their
tomorrow equivalents) are present, PumpSteer prefers the timestamped `raw_*`
list to prevent a shortened numeric list from silently changing the inferred
price interval. A malformed timestamped today list triggers safe mode rather
than falling back to a potentially misaligned numeric list.

For numeric-only lists, PumpSteer infers the interval from the number of
entries. This cannot prove whether a list of 48 values is genuinely made of
30-minute prices or is a truncated 15-minute day; use a provider that exposes
`raw_today` timestamps to verify slot identity. Boolean values (`true` /
`false`) are not valid prices.

---

## Options (configure page)

These can be changed at any time without restarting HA. They take effect on the next
polling cycle after saving.

Changing WaterSteer's enabled state, sensors or control mode restarts only the
WaterSteer module so its independent models and entities start or stop cleanly.
House heating keeps running and its settings and controller behavior are
unchanged. Changing the Ohmigo Active/Bypass relay reloads the whole integration.

The same options can be edited in the sidebar panel: PumpSteer's options under
**Settings → Sensors & Connections** and WaterSteer's under **Settings → WaterSteer**
(administrators only). See [Dashboard Setup](DASHBOARD#built-in-sidebar-panel).

Go to **Settings → Devices & Services → PumpSteer → Configure** to access these options.

| Field | Description | Default |
|---|---|---|
| **Notification service** | Push service for price alerts, e.g. `notify.mobile_app_my_phone`. Leave empty to use HA persistent notifications. | — |
| **Price notification level** | All price alerts, braking only, or none. The Notifications switch remains the master on/off control. | All |
| **Repeat notification cooldown** | Minimum time between repeated alerts of the *same mode*: none (0), 30, 60 or 120 min. Preheating never suppresses the first braking alert, or vice versa. | 0 min (legacy behavior); 60 min recommended |
| **Ohmigo entity** | Number entity to push the fake outdoor temperature to. Leave empty to disable. | — |
| **Ohmigo Active/Bypass relay** | Optional `switch` entity for the physical Ohmigo Active/Bypass relay. Configuring it exposes the separate **Ohmigo Relay Guard** switch. | — |
| **Ohmigo push interval** | Minimum minutes between Ohmigo pushes. | 5 min |
| **Generic output service** | Optional Home Assistant service used by GOS, for example `modbus.write_register`, `mqtt.publish` or `number.set_value`. | — |
| **Generic output payload template** | YAML payload template for GOS. May use the `fake_temp` variable. | — |
| **Generic output interval** | Minimum minutes between Generic Output System calls. | 5 min |
| **Estimated savings: kWh per °C and hour** | Assumed electricity use per °C of signal offset per hour. Used only by the beta **Estimated Savings** sensor; has no effect on control. See [Dashboard Setup](DASHBOARD#how-estimated-savings-is-calculated-beta). | 0.07 |
| **Show PumpSteer panel in the sidebar** | Adds the built-in PumpSteer page to the Home Assistant sidebar. Display only; turning it off removes the page. | Off |
| **Enable WaterSteer (hot water optimization)** | Starts a separate advisory planner. It makes no physical DHW service calls. | Off |
| **Hot water temperature sensor** | Optional tank sensor in °C. With no valid sensor, blocking is never requested. | None |
| **Hot water production signal** | Optional binary or power entity indicating whether the heat pump is already producing hot water. | None |
| **Production signal reports only on change** | Off (default): the production signal must report at least every two hours. On: an unchanged value is accepted without an age limit; only for sources that reliably turn unavailable when communication fails. | Off |
| **Heat pump hygiene program signal** | Optional on/off entity that is on during the heat pump's hygiene cycle. An active or unreliable configured signal prevents blocking. | None |
| **WaterSteer control mode** | *Heat pump – block only* publishes block requests, plus extra hot water for safety recovery as before. *Heat pump – block and extra hot water* also requests extra hot water for planned cheap charges the heat pump does not start on its own; on many heat pumps this engages the immersion heater. Changing the mode restarts WaterSteer; learning data is kept. *Direct ON/OFF control* plans heating of a plain electric water heater through `binary_sensor.pumpsteer_dhw_heating_requested` (safe state on, independent watchdog required; see the [WaterSteer guide](WATERSTEER#control-modes)). | Heat pump – block only |

{: .warning }
WaterSteer is experimental and advisory only (Ghost Mode). Read the
[WaterSteer guide](WATERSTEER), including its safety and responsibility
information, before connecting any request to real hardware.

Hot water normally reuses the configured today/tomorrow electricity price
sensors. The current day's list must pass the same completeness and timestamp
checks as house heating. The tank thresholds (40/45/50/55 °C) and confidence limits are fixed in this
release and are not user settings; they do not replace the heat pump's legionella or
other hygiene controls. Advisory requests require an external automation and
an independent physical block timeout before any real blocking is considered.
The block request expires after 90 seconds without a successful renewal. This
is three 30-second update intervals; expiry itself publishes an off transition.
The tank sensor must have both a report and a changed temperature value within
two hours. Home Assistant's `last_reported` shows a report, while `last_changed`
shows when the value last changed. Repeated equal reports cannot prove that a
fresh temperature was measured. A sensor that reports only on change remains
eligible for up to two hours after its last change; after that, blocking stops
until a new temperature change is observed. A separate heartbeat alone cannot
extend the temperature trust window. Missing, restored or contradictory
timestamps fail open. No extra sensor setting is required.

If no hygiene signal is selected, the status is **unverified**, not inactive.
The advisory request is not sufficient evidence for safe physical blocking.
Any external automation must have a verified hygiene override and independent
physical watchdog; Home Assistant cannot guarantee relay release after a crash.

{: .note }
The notification service is configured directly here in the integration options — no
separate entity or helper needed. Change it at any time without restarting HA.

---

## Number sliders

These appear as entities in the PumpSteer device and can be placed in your dashboard.

---

### 🌡️ Target Temperature

**Entity:** `number.pumpsteer_target_temperature`
**Range:** 16–27 °C · **Step:** 0.5 °C · **Default:** 21 °C

The indoor temperature PumpSteer aims to maintain. The PI controller adjusts the fake
outdoor temperature to drive the heat pump toward this target.

| Setting | Effect |
|---|---|
| Higher | PumpSteer works harder to keep the house warmer |
| Lower | PumpSteer tolerates a cooler indoor temperature |

---

### ☀️ Summer Mode Threshold

**Entity:** `number.pumpsteer_summer_mode_threshold`
**Range:** 10–30 °C · **Step:** 0.5 °C · **Default:** 17 °C

When outdoor temperature reaches this value, PumpSteer enters **summer mode** and
stops controlling the heat pump entirely — passing through the real outdoor temperature
unchanged.

| Setting | Effect |
|---|---|
| Higher | Summer mode activates later (more heating in spring/autumn) |
| Lower | Summer mode activates earlier |

{: .note }
17 °C is the **initial value** of the number entity when it is first created; after
that the entity keeps the value you set. The controller has a separate **fallback** of
18 °C (`DEFAULT_SUMMER_THRESHOLD` in `settings.py`), used only when the entity value
cannot be read. The Thermal Outlook sensor reads the threshold from the integration
options and otherwise uses the same 18 °C fallback, so it does not follow the entity
value. The difference is known and kept unchanged for 2.4.0; it is listed in the
[Roadmap](ROADMAP).

---

### ⚡ Saving Level

**Entity:** `number.pumpsteer_saving_level`
**Range:** 0–5 · **Step:** 1 · **Default:** 3

Controls how aggressively PumpSteer trades comfort for savings during expensive price
periods.

| Level | Behavior | Comfort floor drop allowed |
|---|---|---|
| 0 | Price logic disabled — pure PI control only | 0 °C |
| 1 | Very gentle, barely noticeable | 0.5 °C |
| 2 | Mild saving | 1.0 °C |
| 3 | Balanced *(recommended)* | 1.5 °C |
| 4 | Aggressive saving | 2.0 °C |
| 5 | Maximum saving — noticeable temperature drop | 3.0 °C |

The **comfort floor** is `target − allowed_drop`. When indoor temperature falls below
this floor, the brake releases immediately regardless of price.

{: .note }
At level 0, all price-based logic is disabled. The PI controller runs in pure feedback
mode. This is useful for initial setup and tuning.

---

### 🏠 Brake Ramp Time

**Entity:** `number.pumpsteer_brake_ramp_time`
**Range:** 0.5–10.0 · **Step:** 0.5 · **Default:** 2.0

Controls how long it takes the brake to fully engage (ramp-in) and release (ramp-out).
Set this to match your home's **thermal inertia** — how quickly indoor temperature
responds to changes in heating.

Ramp duration is calculated as:

```
ramp_in  = clamp(value × 6, 15 min, 60 min)
ramp_out = clamp(ramp_in × 0.5, 15 min, 60 min)
```

| Slider value | Ramp in | Ramp out | Suitable for |
|---|---|---|---|
| 0.5–2.5 | 15 min *(min)* | 15 min | Apartments, lightweight houses |
| 3.0 | 18 min | 15 min | Typical Swedish detached house |
| 5.0 | 30 min | 15 min | Larger / heavier houses |
| 7.0 | 42 min | 21 min | Heavy construction |
| 8.0 | 48 min | 24 min | Very heavy construction |
| 9.0 | 54 min | 27 min | Very high thermal mass |
| 10.0 | 60 min *(max)* | 30 min | Exceptional thermal mass |

{: .important }
This slider also controls **pre-brake lead time**. A higher value means PumpSteer
starts the brake ramp earlier before an expensive slot, so the brake is fully engaged
the moment the slot begins. A thermally heavy house needs more lead time.

{: .important }
It also sets the **short-dip bridge window**: a cheap gap between expensive periods is
bridged (brake held) when the next expensive period starts within
`max(BRAKE_HOLD_MINUTES, ramp_in + ramp_out)`. Values up to 2.5 keep the 30-minute
default; 5.0 bridges 45 minutes; 6.0 bridges 54 minutes; 10.0 bridges 90 minutes.

---

## Switches

### 🔥 Preheat Boost

**Entity:** `switch.pumpsteer_preheat_boost`
**Default:** On

When enabled, PumpSteer can build thermal reserve before an upcoming expensive period.
The ordinary PI controller remains the baseline; preheat adds a bounded forecast-driven
boost on top.

Preheat requires:

1. An expensive price period inside the lookahead window
2. Forecast context that supports preheating
3. Remaining thermal headroom above the current indoor temperature
4. The Preheat Boost switch to be on

When ThermalOutlook is available, `preheat_worthwhile` gates the decision and
`preheat_strength` scales the boost. The simpler `_forecast_is_cold()` heuristic is
used only when ThermalOutlook cannot be built.

Preheat is **not** hard-stopped at the normal target temperature. Saving levels 1–5
allow headroom of 0.3 / 0.5 / 0.7 / 1.0 / 1.5 °C above target. Full boost is available
up to target, then tapers linearly and reaches zero at `target + headroom`.

Useful diagnostics on `sensor.pumpsteer`:

- `preheat_headroom_c`
- `preheat_ceiling_c`
- `preheat_headroom_factor`

Disable this switch if you prefer to avoid forecast-based preheating, or if your
weather source is unreliable.

---

### 🔔 Notifications

**Entity:** `switch.pumpsteer_notifications`
**Default:** On

Enables or disables *price* notifications when braking or preheating starts.
The optional **Price notification level** in the integration options selects
all alerts, braking only, or none. Both this switch and the level must permit
an alert for one to be sent.

Braking and preheating notifications include the current electricity price from
the same PumpSteer state that drove the control decision (when valid). Preheating
does not assume that the current price is always cheap.

The optional **Repeat notification cooldown** limits alerts only when re-entering
the *same* mode. Braking and preheating use separate timers; a recent preheating
alert never blocks the first braking alert. These timers reset on an integration
reload or HA restart. With no cooldown configured, existing behavior is preserved.
The cooldown applies only to price notifications, not independent holiday notices
or Relay Guard recovery behavior.

Notifications are sent to the configured service or, if no service is set, via
HA persistent notifications.

---

### 🏖️ Holiday Mode

**Entity:** `switch.pumpsteer_holiday_mode`
**Default:** Off

Lowers the target temperature to `HOLIDAY_TEMP` (default 17 °C) while keeping all
PI and braking logic active. Can also be scheduled using the holiday start/end datetime
helpers.

When the end time is reached, holiday mode deactivates automatically and a notification
is sent.

---

### 📡 Ohmigo Push

**Entity:** `switch.pumpsteer_ohmigo_push`
**Default:** On

Enables or disables automatic pushing of the fake outdoor temperature to the configured
Ohmigo number entity. Toggle this without having to reconfigure the options flow.

Pushes are skipped when:
- The new value is within 0.2 °C of the current Ohmigo value (hysteresis)
- Less than `ohmigo_interval_minutes` have passed since the last push

---

### 🛡️ Ohmigo Relay Guard

**Entity:** `switch.pumpsteer_ohmigo_relay_guard`  
**Created only when:** an **Ohmigo Active/Bypass relay** entity is configured  
**Default on first creation:** Off

The Relay Guard is an optional safety layer for Ohmigo installations where a physical
Active/Bypass relay determines whether PumpSteer's simulated outdoor-temperature signal
is connected to the heat pump.

It is deliberately separate from the PI, price, thermal and setpoint-push logic.

Recovery is allowed only when all three conditions are true:

1. Relay Guard is armed
2. **Ohmigo Push** is explicitly On
3. The configured relay explicitly reports `off`

If the relay is `unknown`, `unavailable`, or missing, PumpSteer sends **no relay
command**. Ohmigo Push Off inhibits recovery but does not change the relay itself.

When eligible, Relay Guard waits briefly for the device/MQTT state to stabilize, then
tries `switch.turn_on` up to three times. Each attempt is followed by state
verification; a successful service call alone is not considered recovery. The relay
must actually report `on`.

The guard checks after relay/Push state changes, at Home Assistant startup, and with a
low-frequency five-minute safety check. Recovery attempts do not overlap.

`safe_mode` does not disable Relay Guard by itself. If Ohmigo Push remains On,
PumpSteer may still be forwarding the real outdoor temperature through Ohmigo, so the
Active signal path is still required.

The guard switch restores its explicit On/Off state across Home Assistant restarts.
Its state attributes expose the configured relay, current guard status, relay/Push
states, recovery attempts, and timestamps for the last recovery/failure.

---

## `settings.py` — Advanced constants

These are module-level constants in `custom_components/pumpsteer/settings.py`.
They are evaluated once at import time and require a **full HA restart** (not just
reload) to take effect after editing.

{: .warning }
Only change these if you understand the control logic. Incorrect values can cause
erratic behavior or loss of comfort.

---

### Fake temperature limits

```python
MIN_FAKE_TEMP: Final[float] = -20.0
MAX_FAKE_TEMP: Final[float] = 25.0
```

Hard bounds on the fake outdoor temperature output. PumpSteer will never send a value
outside this range regardless of PI demand or brake state.

Adjust `MIN_FAKE_TEMP` if your heat pump needs a colder signal to heat at maximum
capacity. Adjust `MAX_FAKE_TEMP` if your system behaves oddly at high fake temperatures.

---

### PI controller

```python
PID_KP: Final[float] = 2.4
PID_KI: Final[float] = 0.035
PID_KD: Final[float] = 0.0
PID_INTEGRAL_CLAMP: Final[float] = 6.0
PID_OUTPUT_CLAMP: Final[float] = 12.0
```

| Constant | Effect |
|---|---|
| `PID_KP` | Proportional gain — how strongly PumpSteer reacts to current error. Higher = faster but may oscillate. |
| `PID_KI` | Integral gain — corrects long-term drift. Higher = faster correction but more windup risk. |
| `PID_KD` | Derivative gain — damps fast changes. Leave at 0.0 unless specifically tuning for overshoot. |
| `PID_INTEGRAL_CLAMP` | Maximum absolute value of the integral term. Prevents windup during extended braking. |
| `PID_OUTPUT_CLAMP` | Maximum °C the PI output can add or subtract from the outdoor temperature. |

See the [Tuning Guide](TUNING) for guidance on adjusting these values.

---

### Price classification

```python
PRICE_PERCENTILE_CHEAP: Final[float] = 30.0
PRICE_PERCENTILE_EXPENSIVE: Final[float] = 80.0
ABSOLUTE_CHEAP_LIMIT: Final[float] = 0.50   # SEK/kWh
```

Prices are classified relative to today's price spread:

- Below P30 → `cheap`
- P30 to P80 → `normal`
- Above P80 → `expensive`

If P80 for the day is below `ABSOLUTE_CHEAP_LIMIT`, all slots are classified as cheap
(no braking on days when electricity is universally cheap).

---

### Brake strength

```python
BRAKE_DELTA_C: Final[float] = 15.0
```

How many degrees above real outdoor temperature the fake temperature is pushed during
full braking. A higher value makes the heat pump reduce output more aggressively.

Typical range: 10–15 °C. 10 °C is a conservative brake; the default 15 °C gives very
strong braking on most heating systems.

---

### Brake hold time

```python
BRAKE_HOLD_MINUTES: Final[float] = 30.0
```

This is the minimum bridge window. The effective window is
`max(BRAKE_HOLD_MINUTES, ramp_in + ramp_out)`, so heavier houses (higher Brake Ramp Time)
bridge longer gaps.
A gap is held only when the next expensive period starts within this window; otherwise
the brake begins ramping out immediately. During a bridge the existing brake factor is
held flat rather than ramped higher.

---

### Preheat boost strength

```python
PREHEAT_BOOST_C: Final[float] = 4.0
```

Maximum extra heating demand (in °C equivalent) available to preheat mode.
The effective boost is scaled by the preheat ramp, ThermalOutlook
`preheat_strength` when available, and the remaining thermal-headroom factor.
It is then added on top of the ordinary PI demand.

---

### Price lookahead

```python
PRICE_LOOKAHEAD_HOURS: Final[int] = 6
```

How many hours ahead PumpSteer scans for upcoming expensive periods when deciding
whether to pre-brake or preheat.

---

### Ramp timing constants

```python
RAMP_SCALE: Final[float] = 6.0
RAMP_MIN_MINUTES: Final[float] = 15.0
RAMP_MAX_MINUTES: Final[float] = 60.0
RAMP_OUT_FACTOR: Final[float] = 0.5
```

`RAMP_SCALE` multiplies the house inertia slider value to get ramp duration in minutes.
`RAMP_OUT_FACTOR` makes the ramp-out faster than ramp-in (0.5 = 50% of ramp-in duration).

---

### Comfort floor

```python
COMFORT_FLOOR_BY_AGGRESSIVENESS: Final[List[float]] = [
    0.0,   # 0 — pure PI
    0.5,   # 1 — very gentle
    1.0,   # 2 — mild
    1.5,   # 3 — balanced
    2.0,   # 4 — aggressive
    3.0,   # 5 — maximum
]
```

The allowed indoor temperature drop below target at each aggressiveness level.
When `indoor < target − floor`, the brake releases immediately.

---

### Holiday temperature

```python
HOLIDAY_TEMP: Final[float] = 17.0
```

The target temperature used when holiday mode is active.

---

### Preheat on missing forecast

```python
PREHEAT_ON_MISSING_FORECAST: Final[bool] = False
```

Controls what happens when forecast data is unavailable:
- `False` *(default)* — preheat boost does not trigger when forecast is missing
- `True` — missing forecast is treated as cold weather; preheat may trigger

The default `False` is safer: it avoids unnecessary preheating if the weather entity
is misconfigured or temporarily unavailable.
