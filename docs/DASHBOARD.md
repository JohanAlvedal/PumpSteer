---
layout: default
title: Dashboard Setup
nav_order: 4
---

# 📊 Dashboard Setup
{: .no_toc }

<details open markdown="block">
  <summary>Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

{: .important }
The YAML examples below are based on a real PumpSteer installation and may need to be
adapted to match your setup. In particular, replace any entity IDs that are specific
to this installation (such as `sensor.elpris_spot_avgifter` and `sensor.temperatur_nu`)
with your own entity IDs. All PumpSteer-owned entities (prefixed `sensor.pumpsteer`,
`number.pumpsteer`, `switch.pumpsteer`, `datetime.pumpsteer`) are registered
automatically. They match a new installation; installations first set up with an older
PumpSteer version may keep earlier IDs (for example `number.pumpsteer_house_inertia`
instead of `number.pumpsteer_brake_ramp_time`).

---

## Built-in sidebar panel

PumpSteer can add its own page to the Home Assistant sidebar. No custom cards
or HACS frontend plugins are needed, and it works fully locally.

**Enable it:** Settings → Devices & services → PumpSteer → Configure →
**Show PumpSteer panel in the sidebar**. Turning the option off removes the page.

{: .note }
Screenshots of the panel are not included on this page yet. The descriptions
below follow the panel in this release.

### Navigation

The main menu is **PumpSteer | WaterSteer | Settings**, with Settings always
right-most. Settings has three sub-tabs:

| Sub-tab | Who sees it | Contents |
|---|---|---|
| **Sensors & Connections** | Administrators | All PumpSteer integration options, grouped and explained |
| **WaterSteer** | Administrators | WaterSteer's own settings form |
| **Debug** | Every panel user | Read-only diagnostics and the JSON export |

The WaterSteer main tab is shown to administrators, and to other users only
when WaterSteer is enabled. A non-administrator who opens Settings lands on
Debug. With more than one PumpSteer instance, buttons below the menu select
the instance.

### PumpSteer tab

- the signal sent to the heat pump next to the real outdoor temperature
- indoor vs target temperature, current price and P30/P80 class
- price bars for the next 24 hours (from the `price_plan` attribute on
  `sensor.pumpsteer`) with the expected action per slot
- a plain-language explanation of the current mode
- the **Estimated Savings** chart (7 days, 30 days, year) — beta, see below
- a comfort history chart (indoor vs target with brake/preheat periods)
- saving level, target temperature, summer threshold, preheat boost, holiday
  mode and Brake Ramp Time, each with a **?** explaining what it does. These
  controls change the normal PumpSteer number and switch entities.

Turning on holiday mode from the panel asks for confirmation first, since it
lowers the target to 17 °C. The dialog can also schedule a period using
`datetime.pumpsteer_holiday_start` / `datetime.pumpsteer_holiday_end`.

### WaterSteer tab

Shows WaterSteer's status for the **saved** configuration: tank temperature,
status, current request, decision reason, next planned heating, estimated
remaining time, learning and confidence, hygiene status and safety warnings,
plus the **WaterSteer Plan** and **WaterSteer History** charts. Requests are
labelled as advisory. Administrators get a button to Settings → WaterSteer.
A **Safety and responsibility** card explains the feature's limits. See the
[WaterSteer guide](WATERSTEER) for details.

### Settings → Sensors & Connections (administrators)

All PumpSteer options from the integration's **Configure** dialog, in
grouped sections:

- indoor temperature, up to three weighted indoor sensors, with a plain-language
  explanation of weights and a read-only preview of effective shares and the
  calculated temperature;
- outdoor temperature source (*Own sensors*, *Weather only* or *Weighted
  combination*), primary and backup outdoor sensors, outdoor weights and a
  preview of the weather/own-sensor difference;
- today's and tomorrow's electricity prices and the weather entity;
- notification service, level and repeat cooldown;
- Ohmigo number output, optional Active/Bypass relay and push interval;
- Generic Output System service, YAML/Jinja payload and interval;
- savings estimate coefficient and sidebar-panel visibility;
- live On/Off switches for price notifications, Ohmigo Push and Relay Guard
  (arming Relay Guard asks for confirmation).

### Settings → WaterSteer (administrators)

WaterSteer's six options (enable, control mode, tank temperature, production
signal, change-driven production reporting and hygiene signal) with their own
**Save settings** and **Discard changes** buttons. Saving one form never
changes unsaved edits in the other. A **Safety and responsibility** card is
shown above the form.

### How the settings forms work

- **Free editing, validation on save.** Edits stay in a draft. Empty or
  partial values are allowed while typing, and numbers accept both `2.5` and
  `2,5`. **Save settings** checks every field, marks each invalid field,
  moves focus to the first one and saves nothing until all are valid. The
  backend validates again. **Discard changes** restores the saved values.
- **Searchable sensor pickers.** Search by friendly name or `entity_id`, or
  type/paste a full `entity_id`. Suggestions are filtered by domain, unit and
  sensor type. A configured sensor that is missing or unavailable is shown
  as it is and never cleared automatically. Status badges use text and
  symbols (✓ compatible, ⚠ unavailable/incomplete or needs review,
  ✕ configuration error). **A price sensor's ✓ does not guarantee its
  day-long slot/timestamp integrity**; the controller validates live price
  lists on every cycle.
- **Drafts are kept** when you switch between tabs and are kept per
  integration instance.
- **Concurrent edits are detected.** If the same setting was changed
  elsewhere meanwhile (another browser or the Configure dialog), the save is
  refused with a conflict message and nothing is written. Unrelated options
  are preserved. No settings file is edited.

### Settings → Debug

Read-only and available to every panel user: the selected PumpSteer entity's
state, operating mode, input temperatures, price/braking data, Thermal
Learning diagnostics and expandable raw attributes. The controller status sensor
(`sensor.pumpsteer_controller_status` by default) keeps startup, Safe Mode and
errors visible even if the virtual temperature is unavailable. Use this entity
instead of relying on the numeric sensor's mode attribute in custom dashboards.
With WaterSteer enabled,
a **WaterSteer – decision details** section shows the latest published
decision, the stage that decided it and the full decision chain.

The **Download debug data** button saves a timestamped
`pumpsteer-debug-*.json` file locally in your browser, for GitHub issues or
AI-assisted troubleshooting. It is a bounded, allowlisted snapshot of
control attributes, price-slot samples, thermal predictions, weighted sensor
health, output statuses and WaterSteer diagnostics (and, for administrators,
anonymized summaries of configured inputs).

**Privacy:** the export is **not** a raw Home Assistant state, configuration or
log dump. It excludes entity IDs, device names, notification recipients,
MQTT/Modbus payload templates, authentication tokens and arbitrary
attributes, and it is not sent anywhere. Review the JSON before attaching it
to a public issue. It is a snapshot of the moment it was downloaded, not a
historical log.

### Light and dark theme

The panel follows Home Assistant's light, dark and custom themes. A theme
button at the top right offers **Auto – follows Home Assistant** (default),
**Light** and **Dark** for the panel only. The choice is stored per browser and
does not change Home Assistant's theme, other dashboards or other users.

### Mobile

The panel adapts to narrow screens; the Home Assistant menu button appears in
the header on mobile.

If the page looks outdated after an update, reload the browser (the panel file
is cache-busted on its modification time, but some browsers and the companion
app hold on to it).

### How Estimated Savings is calculated (beta)

{: .warning }
Estimated Savings is a **beta** feature. The method and the default
`savings_kwh_per_c_hour` may change in later releases. The sensor carries the
attribute `beta: true`. If you don't want it, disable the entity under
Settings → Entities; the panel then hides the savings section.

`sensor.pumpsteer_estimated_savings` is an **estimate, not a measurement**. Nobody
can observe the same day without PumpSteer. The sensor never affects control.

For every control cycle:

```
offset_c  = signal sent − signal PI would send without price logic
            (positive while braking, negative while preheating)
kWh       = savings_kwh_per_c_hour × offset_c × hours
value     = kWh × (price now − today's mean price)
```

Only the *shift* of energy in time is valued: every braked kWh is assumed to be
bought back later at today's mean price, and every preheated kWh replaces one
that would have been bought at that price. Precool, summer mode and pure PI
regulation are not counted.

`savings_kwh_per_c_hour` (options, default 0.07) is the assumed electricity use
per °C of signal offset per hour. 0.07 roughly matches a house losing ~200 W/K
with a COP of ~3. Tune it to your house; it only changes the estimate.

The sensor uses `state_class: total`, so Home Assistant keeps long-term
statistics. The chart reads those statistics, which are compiled once per hour,
so a fresh install shows no bars for the first hour.

---

## Prerequisites

Install these cards via HACS (Home Assistant 2026.10 or older) or the Marketplace
(**Settings** → **Marketplace**, Home Assistant 2026.11 or newer) before using the
dashboard templates:

- [**mini-graph-card**](https://github.com/kalkih/mini-graph-card) — for temperature and price charts
- [**apexcharts-card**](https://github.com/RomRider/apexcharts-card) — for the braking vs price chart

---

## Ready-made example files

The repository includes ready-to-use example files in the [`other/`](https://github.com/JohanAlvedal/PumpSteer/tree/main/other) folder.
These are based on a real installation and are a good starting point.

{: .note }
All files in `other/` contain entity IDs specific to one installation.
You will need to replace price sensor IDs, outdoor temperature entity IDs,
and Nordpool config entry IDs with your own before using them.

### `packages.yaml`

A Home Assistant [package file](https://www.home-assistant.io/docs/configuration/packages/)
that adds helper template sensors on top of the built-in PumpSteer entities:

| Sensor | Description |
|---|---|
| `sensor.pumpsteer_operating_mode` | Human-readable mode with icon (Regulating / Saving / Pre-heating / etc.) |
| `sensor.pumpsteer_status` | One-line status summary with emoji |
| `sensor.pumpsteer_price` | Price category as readable text (Cheap / Normal / Expensive) |
| `sensor.pumpsteer_temperature_difference` | Indoor vs target temperature delta |
| `sensor.pumpsteer_fake_temp_delta` | Virtual vs real outdoor temperature delta |
| `sensor.pumpsteer_brake_factor` | Brake factor as percentage (0–100 %) |
| `sensor.pumpsteer_is_saving` | Boolean — true when in braking, brake_hold, pre_braking, or preheating mode |
| `sensor.pumpsteer_holiday_status` | Holiday mode state with scheduled start/end times |
| `sensor.pumpsteer_price_thresholds` | P30/P80 thresholds as a readable string |

Add it to your HA config by placing the file in your `packages/` folder (for example as
`packages/pumpsteer.yaml`) and adding
this to `configuration.yaml` if not already present:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

### `nordpool.yaml`

A complete Nordpool price package for SE3 (Sweden) that creates:

- `sensor.elpris_today` — current price including markup, with full `today` raw list
- `sensor.elpris_tomorrow` — tomorrow's prices as raw list (available from ~13:00)
- `sensor.elpris_spot_avgifter` — current price with `min`/`max` attributes
- `sensor.elpriskoefficient` — relative price level for the day
- `sensor.nordpool_price_band` — very_cheap / cheap / normal / expensive / very_expensive
- `binary_sensor.elpris_ok` — true when price is below threshold

{: .important }
This package requires the built-in [Nord Pool integration](https://www.home-assistant.io/integrations/nordpool/)
(it uses the `nordpool.get_prices_for_date` action) and a hardcoded `config_entry` ID. You must replace `01KHAXM5D239V0B77VNTXXXXXX`
with your own Nordpool config entry ID, found under
**Settings → Devices & Services → Nordpool → Configure**.

### `pumpsteer_cards_for_lovelace`

A complete Lovelace dashboard layout including:

- Glance card with mode, price category and saving status
- Settings panel with all PumpSteer controls
- Status details card (P30/P80, brake factor, heating demand)
- Temperature history chart (virtual vs real outdoor)
- Price vs P30/P80 chart (mini-graph-card)
- Full ApexCharts card: braking factor vs price vs P80 over 24h

The glance, status and chart cards use the helper template sensors from
[`packages.yaml`](#packagesyaml); install that package first. Minutes until the next
expensive period come from the `minutes_until_expensive` attribute on
`sensor.pumpsteer`.

Copy individual cards from this file into your own dashboard via the
**Raw Configuration Editor**.

### `nordpool_lovelacecard.yaml`

A dashboard view for the Nord Pool price sensors created by `nordpool.yaml`.

---

## PumpSteer entities reference

### Sensors

| Entity | State | Key attributes |
|---|---|---|
| `sensor.pumpsteer` | Fake outdoor temperature (°C) | `mode`, `price_category`, `current_price`, `current_price_unit`, `brake_factor`, `heating_demand_c`, `p30`, `p80`, `indoor_temperature`, `outdoor_temperature`, `minutes_until_expensive`, `price_offset_c`, `price_reference`, `price_plan`, `status`, `last_updated` |
| `sensor.pumpsteer_thermal_outlook` | `preheat` / `precool` / `idle` | `preheat_worthwhile`, `preheat_strength`, `expected_drop_c`, `warming_trend`, `cooling_trend`, `precool_risk`, `night_min_temp`, `day_max_temp` |
| `sensor.pumpsteer_indoor_temperature` | Validated indoor temperature used for control (°C) | — |
| `sensor.pumpsteer_outdoor_temperature` | Validated real outdoor temperature used for control (°C) | — |
| `sensor.pumpsteer_estimated_savings` | Accumulated estimated value (currency) — beta | `reduced_kwh`, `added_kwh`, `kwh_per_c_hour`, `method`, `beta` |
| `sensor.pumpsteer_dhw_temperature` | Validated tank temperature (°C), when enabled | — |
| `sensor.pumpsteer_dhw_status` | Advisory hot water decision | `reason`, `explanation`, `next_charge`, `price_plan_status`, `price_reason` (price source status), `price_plan_reason` (planner window choice), `learning_status`, `hygiene_status`, `control_mode`, `advisory_only`, `decision_stage`, `production_active` (true, false or null) |
| `sensor.pumpsteer_dhw_remaining` | Estimated minutes until comfort minimum | `basis`, `learning_status`, `margin_source`, `margin_reason`, `usage_adjusted` |
| `sensor.pumpsteer_dhw_confidence` | Internal model confidence, not measured accuracy | `meaning`, `heating_rate_c_per_hour`, `passive_loss_c_per_hour` (learned loss), `loss_model`, `passive_hours`, `passive_segment_count`, `heating_segment_count`, `validation_error_c`, `usage_confidence` (data coverage, not forecast accuracy) |

### Binary sensors

| Entity | Meaning |
|---|---|
| `binary_sensor.pumpsteer_dhw_block_requested` | On requests blocking; off allows normal production. It does not confirm physical state. |
| `binary_sensor.pumpsteer_dhw_extra_requested` | Advisory extra hot water request; never an automatic action. |
| `binary_sensor.pumpsteer_dhw_heating_requested` | Direct ON/OFF control mode only. On requests heating of a plain electric water heater; off is a planned pause. Unavailable or unknown must be treated as on. It does not confirm physical state. |
| `binary_sensor.pumpsteer_dhw_safety` | On when a safety warning or input fallback is active. |

### Numbers

| Entity | Description |
|---|---|
| `number.pumpsteer_target_temperature` | Target indoor temperature |
| `number.pumpsteer_summer_mode_threshold` | Summer mode activation temperature |
| `number.pumpsteer_saving_level` | Aggressiveness / saving level (0–5) |
| `number.pumpsteer_brake_ramp_time` | Brake ramp time (house inertia) |

### Switches

| Entity | Description |
|---|---|
| `switch.pumpsteer_preheat_boost` | Preheat boost on/off |
| `switch.pumpsteer_notifications` | Price notifications on/off |
| `switch.pumpsteer_holiday_mode` | Holiday mode on/off |
| `switch.pumpsteer_ohmigo_push` | Ohmigo push on/off |
| `switch.pumpsteer_ohmigo_relay_guard` | Optional Active/Bypass relay recovery guard; only exists when a relay is configured |

### Datetime helpers

| Entity | Description |
|---|---|
| `datetime.pumpsteer_holiday_start` | Holiday start (auto-activates holiday mode) |
| `datetime.pumpsteer_holiday_end` | Holiday end (auto-deactivates holiday mode) |

---

## Control panel

Settings and switches for quick adjustment directly from the dashboard.

{: .note }
This example uses `sensor.elpris_spot_avgifter` as the electricity price entity.
Replace this with your own price sensor entity ID.

```yaml
type: grid
columns: 1
cards:
  - type: vertical-stack
    cards:
      - type: glance
        show_name: true
        show_icon: true
        show_state: true
        columns: 3
        entities:
          - entity: sensor.pumpsteer_operating_mode
            name: Mode
          - entity: sensor.pumpsteer_price
            name: Price
          - entity: sensor.pumpsteer_brake_factor
            name: Brake
  - type: vertical-stack
    cards:
      - type: entities
        title: Settings
        show_header_toggle: false
        entities:
          - entity: number.pumpsteer_target_temperature
            name: Target Temperature
            icon: mdi:thermometer
          - entity: number.pumpsteer_saving_level
            name: Aggressiveness (0 = Off, 5 = Max)
            icon: mdi:lightning-bolt-circle
          - entity: number.pumpsteer_summer_mode_threshold
            name: Summer Threshold
            icon: mdi:weather-sunny
          - entity: number.pumpsteer_brake_ramp_time
            icon: mdi:home-thermometer
          - entity: switch.pumpsteer_notifications
            name: Notifications
          - entity: switch.pumpsteer_ohmigo_push
            name: Ohmigo Push
          - entity: switch.pumpsteer_preheat_boost
          - entity: datetime.pumpsteer_holiday_start
            name: Holiday Start
          - entity: datetime.pumpsteer_holiday_end
            name: Holiday End
          - entity: switch.pumpsteer_holiday_mode
            name: Holiday Mode
          - entity: sensor.pumpsteer_thermal_outlook
  - type: custom:mini-graph-card
    name: Price vs P30 / P80 (12h)
    hours_to_show: 12
    points_per_hour: 4
    line_width: 3
    font_size: 75
    animate: true
    show:
      labels: false
      legend: true
      icon: false
    entities:
      - entity: sensor.elpris_spot_avgifter  # ← replace with your price entity
        name: Price
        show_state: true
      - entity: sensor.pumpsteer
        attribute: p30
        name: P30
        show_state: true
      - entity: sensor.pumpsteer
        attribute: p80
        name: P80
        show_state: true
```

---

## Data overview

Detailed status card showing all sensor attributes.

{: .note }
Replace `sensor.elpris_spot_avgifter` with your electricity price entity ID.

```yaml
type: grid
cards:
  - type: entities
    title: PumpSteer Data
    entities:
      - type: attribute
        entity: sensor.pumpsteer
        attribute: status
        name: Status
        icon: mdi:check-circle
      - type: attribute
        entity: sensor.pumpsteer
        attribute: mode
        name: Mode
        icon: mdi:cog
      - type: attribute
        entity: sensor.pumpsteer
        attribute: price_category
        name: Price Category
        icon: mdi:tag
      - entity: sensor.pumpsteer
        icon: mdi:thermometer-chevron-down
        name: Virtual Outdoor Temperature
        secondary_info: last-changed
      - type: attribute
        entity: sensor.pumpsteer
        attribute: indoor_temperature
        name: Indoor Temperature
        suffix: °C
        icon: mdi:home-thermometer
      - type: attribute
        entity: sensor.pumpsteer
        attribute: outdoor_temperature
        name: Outdoor Temperature
        suffix: °C
        icon: mdi:thermometer
      - type: attribute
        entity: sensor.pumpsteer
        attribute: p30
        name: Price P30 Today
        suffix: SEK/kWh
        icon: mdi:chart-bell-curve
      - type: attribute
        entity: sensor.pumpsteer
        attribute: p80
        name: Price P80 Today
        suffix: SEK/kWh
        icon: mdi:chart-bell-curve
      - entity: sensor.elpris_spot_avgifter  # ← replace with your price entity
        name: Price Now
        secondary_info: last-changed
      - type: attribute
        entity: sensor.pumpsteer
        attribute: last_updated
        name: Last Updated
        icon: mdi:clock-outline
      - type: attribute
        entity: sensor.pumpsteer
        attribute: minutes_until_expensive
        name: Minutes to Expensive
        icon: mdi:chart-bell-curve
        suffix: min
  - type: custom:mini-graph-card
    name: Real vs PumpSteer Temperatures
    icon: mdi:thermometer-lines
    entities:
      - entity: sensor.pumpsteer
        name: PumpSteer Temp
        color: "#e87d0d"
        show_state: true
      - entity: sensor.temperatur_nu  # ← replace with your outdoor temp entity
        name: Outdoor Temp
        color: "#44739e"
        show_state: true
    hours_to_show: 24
    points_per_hour: 4
    line_width: 2
    smoothing: true
    show:
      labels: true
      points: false
      legend: true
      fill: fade
```

---

## Mode color indicator

A template sensor for color-coding the current mode — useful in custom cards.
Add this to `configuration.yaml` or a package file:

{% raw %}
```yaml
template:
  - sensor:
      - name: PumpSteer Mode Color
        state: >
          {% set mode = state_attr('sensor.pumpsteer', 'mode') %}
          {% if mode == 'braking' %} red
          {% elif mode == 'brake_hold' %} amber
          {% elif mode == 'pre_braking' %} orange
          {% elif mode == 'preheating' %} blue
          {% elif mode == 'summer_mode' %} yellow
          {% elif mode == 'safe_mode' %} grey
          {% else %} green
          {% endif %}
```
{% endraw %}

---
