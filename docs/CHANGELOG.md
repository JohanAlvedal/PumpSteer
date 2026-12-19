---
layout: default
title: Changelog
nav_order: 11
---

# 📋 Changelog

All notable changes are documented here.
Versions follow [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

**Planned as 2.4.0 on 2026-12-20 (not yet released).** When the release is
approved, this section becomes `## [2.4.0]` together with the version bump.

Draft prepared during the feature freeze on `develop`. The version number in
`manifest.json` is still `2.3.1-beta.4`; it is bumped only when the release is
approved. This entry summarizes everything since the last stable release
**2.3.0**; the 2.3.1 beta entries below have the details.

### Added
- **WaterSteer** (optional, **experimental**, off by default): an independent,
  advisory-only domestic hot water planner (Ghost Mode). It learns tank heat
  loss, heating rate and usage pattern, reads PumpSteer's validated prices and
  publishes advisory `pumpsteer_dhw_*` entities, a WaterSteer tab with plan
  and history charts, and decision diagnostics in Settings → Debug. Control
  modes: *Heat pump – block only* (default), *Heat pump – block and extra hot
  water* and *Direct ON/OFF control* for plain electric water heaters. It
  makes no physical service calls. See the
  [WaterSteer guide](WATERSTEER).
- **Settings → WaterSteer**: WaterSteer's own settings form with separate save
  and discard ([#317](https://github.com/JohanAlvedal/PumpSteer/pull/317)).
- **WaterSteer safety and responsibility information** in Swedish and English
  in the panel (WaterSteer tab and Settings → WaterSteer), the README and the
  documentation. Information only; no confirmation step or new setting.
- **Outdoor temperature source**: own sensors (default), weather only, or a
  weighted combination; optional **backup outdoor sensor** with failover
  ([#300](https://github.com/JohanAlvedal/PumpSteer/pull/300)).
- **Up to three weighted indoor sensors** with automatic reweighting
  ([#299](https://github.com/JohanAlvedal/PumpSteer/pull/299)).
- **Guided settings in the panel** (Settings → Sensors & Connections) for all
  integration options ([#304](https://github.com/JohanAlvedal/PumpSteer/pull/304),
  [#305](https://github.com/JohanAlvedal/PumpSteer/pull/305)).
- **Settings → Debug** with **Download debug data** (allowlisted JSON snapshot)
  ([#308](https://github.com/JohanAlvedal/PumpSteer/pull/308)).
- Diagnostic-only thermal shadow predictions at 60/120/180 minutes
  ([#303](https://github.com/JohanAlvedal/PumpSteer/pull/303)).

### Improved
- Panel menu **PumpSteer | WaterSteer | Settings**; free editing with
  validation on save, searchable sensor pickers, decimal comma, drafts kept
  across tabs, weighting explanation with preview.
- Light/dark and custom theme support, plus a per-panel Auto/Light/Dark choice.
- Live On/Off controls with pending and failure feedback
  ([#309](https://github.com/JohanAlvedal/PumpSteer/pull/309)).
- Hourly weather forecasts are reused for up to five minutes across control and
  Thermal Outlook ([#316](https://github.com/JohanAlvedal/PumpSteer/pull/316)).
- The options dialog and the panel detect concurrent edits (`concurrent_change`)
  instead of overwriting each other.

### Fixed
- Thermal confidence is judged against the size of the predicted drops
  ([#298](https://github.com/JohanAlvedal/PumpSteer/pull/298),
  [#313](https://github.com/JohanAlvedal/PumpSteer/pull/313)).
- Relay Guard keeps valid writes across report-clock-only updates
  ([#312](https://github.com/JohanAlvedal/PumpSteer/pull/312)).
- WaterSteer learning is kept across Home Assistant restarts.
- The Home Assistant setup and options dialogs are fully translated into
  Swedish (`sv`); labels for the weather entity and tomorrow's price sensor
  and two error messages were missing in all languages.
- The Lovelace example in `other/` no longer refers to entities that are not
  created.

### Behavioral changes
- **Ohmigo resolution 0.1 °C**: PumpSteer now sends Ohmigo temperature values
  rounded to 0.1 °C instead of 0.5 °C. The configured push interval and 0.2 °C
  hysteresis are unchanged. Verify that your configured output entity accepts
  values with 0.1 °C resolution before upgrading. This applies to the Ohmigo
  number entity and to any other number entity connected to the Ohmigo output.
- **Relay Guard** follows the selected active outdoor source and the configured
  indoor sensor mix during a write; report-clock-only updates and unrelated
  standby sensors no longer revoke a valid write
  ([#312](https://github.com/JohanAlvedal/PumpSteer/pull/312)).
- **Thermal confidence** may be lower after upgrading, because it is now judged
  against the size of the predicted drops. Learned data is kept. Confidence is
  evaluated continuously and can improve as new valid observations are
  collected.
- **Safe Mode status text** lists the outdoor sources when a weather, weighted
  or backup outdoor configuration is used. The single-sensor text is unchanged.
- **Startup stability:** wait 60 seconds after Home Assistant starts (no
  temperature output), retry missing temperature inputs every 15 seconds, and
  refresh valid temperature reports before calculation. A change above 0.1 °C
  during physical dispatch still blocks pending stale writes without sending
  the controller into Safe Mode; invalid/lost sources still trigger the
  safety path. Reloading PumpSteer while HA is running remains immediate.
- Changing only WaterSteer settings restarts only the WaterSteer module, not
  the house control.

### Documentation
- New [WaterSteer guide](WATERSTEER); README, Installation, Configuration,
  Dashboard, Troubleshooting, Architecture, Roadmap and Design Decisions
  reviewed against the code. Adaptive learning principles for WaterSteer
  recorded in Design Decisions.

### Breaking changes
- **Minimum Home Assistant version raised to 2026.1.0** (`hacs.json`). From
  2.4.0, PumpSteer prioritizes current Home Assistant versions over older
  installations. Update Home Assistant before updating PumpSteer. Existing
  backward-compatibility code is kept.
- **Ohmigo users**: verify before upgrading that the configured output entity
  accepts values with 0.1 °C resolution (see *Behavioral changes*).

### Compatibility and upgrade
- Apart from the Home Assistant minimum, no breaking changes. Existing installations keep their
  configuration and entity IDs, and behave as before apart from the
  behavioral changes above; new options default to the previous
  behavior (own outdoor sensor, single indoor sensor, WaterSteer off).
- Learned data is kept. Thermal confidence may drop after upgrading from 2.3.0
  because older validation data is judged on the stricter scale.
- Restart Home Assistant fully after upgrading.
- Final release notes: `release-notes/v2.4.0.md` in the repository.


## [2.3.1-beta.4] — WaterSteer control modes (Pre-release)

### Added
- **WaterSteer control modes** ([#314](https://github.com/JohanAlvedal/PumpSteer/pull/314)): new option `hot_water_control_mode` in the options dialog and the WaterSteer panel.
  - *Heat pump – block only* (default): unchanged behavior. `binary_sensor.pumpsteer_dhw_block_requested` requests blocking; `binary_sensor.pumpsteer_dhw_extra_requested` is still suggested for critical recovery, boost and comfort recovery as before.
  - *Heat pump – block and extra hot water*: also requests extra hot water for price-planned charges the heat pump does not start within its learned start delay. The panel and options dialog warn that this can engage the immersion heater.
  - *Direct ON/OFF control*: for plain electric water heaters without their own smart control. WaterSteer plans heating from tank temperature, thermal model, expected use and electricity price, and publishes the new `binary_sensor.pumpsteer_dhw_heating_requested` (created only in this mode). Block and extra are always off in this mode.
- The mode is shown as the status sensor attribute `control_mode` and in the diagnostics.

### Safety and compatibility
- All signals remain advisory; PumpSteer makes no physical DHW service calls.
- Direct control fails safe to **on**: every fallback, expiry, reload, error, guard and hold limit requests heating so the heater's own thermostat decides. Automations must treat an unavailable or unknown heating request as on. An independent watchdog that works without Home Assistant is required, and the heater's thermostat, overheating protection and hygiene functions always take precedence.
- In direct mode a charge ends at its target, after 3 hours, or after 15 minutes of observed zero heater power; a missing temperature rise alone is never treated as the thermostat switching off.
- Existing installations keep block only. No reset of learning data, no changed entity IDs or storage keys; changing the mode restarts WaterSteer.

## [2.3.1-beta.3] — Flexible outdoor temperature sources and WaterSteer (Pre-release)

### Added
- **Outdoor temperature source** ([#314](https://github.com/JohanAlvedal/PumpSteer/pull/314)): optional `outdoor_source_mode` with *Own sensors* (default, unchanged primary/backup behavior), *Weather only* (current temperature of the configured weather entity, own sensors as optional fallback) and *Weighted combination* (primary/backup pair weighted against the weather). Available in the setup dialog, options dialog and panel, with a read-only preview and a suggestion to use the weather temperature on new configurations.
- **WaterSteer** (optional advisory domestic hot water optimization, disabled by default): plan and history charts, decision diagnostics in Debug and the debug export, support for change-driven production sensors.
- **Panel**: main menu PumpSteer | WaterSteer | Settings, free editing with validation on save, searchable sensor pickers, decimal comma, weighting explanation with preview, light/dark theme support and a per-panel Auto/Light/Dark theme picker.

### Fixed
- WaterSteer learning is kept across Home Assistant restarts.
- Relay Guard keeps valid writes across report-clock-only updates; measured temperature drops are kept separate from legacy validation errors.

### Safety and compatibility
- Weather outdoor data is rejected when unavailable, restored, older than 2 hours, outside −50…+50 °C or in an unsupported unit, and rejoins after two healthy cycles. Relay Guard also watches the weather entity in weather and weighted modes. Without any valid outdoor source PumpSteer enters Safe Mode as before.
- Existing installations keep their behavior. No reset of thermal learning data, no changed entity IDs, configuration keys or storage keys.

## [2.3.1-beta.2] — Backup outdoor sensor, debug export and live control feedback (Pre-release)

### Added
- **Optional backup outdoor temperature sensor** ([#300](https://github.com/JohanAlvedal/PumpSteer/pull/300)): configure a secondary outdoor sensor in Home Assistant or the built-in panel. The controller switches immediately to a valid backup when the primary is unavailable, rejects restored/invalid input and returns to a recovered primary after two consecutive valid control cycles. Both sources unavailable still trigger Safe Mode. Existing single-sensor installations retain their previous behavior.
- The active outdoor source is shown in read-only outdoor temperature attributes when a backup is configured. A sensor-source change invalidates thermal validation as appropriate.
- **Download debug data** on the Diagnostics / Debug page ([#308](https://github.com/JohanAlvedal/PumpSteer/pull/308)): save a timestamped JSON snapshot locally for GitHub issues or AI-assisted troubleshooting. Selected control, temperature, price, thermal and output diagnostics are included; config secrets, entity IDs and arbitrary Home Assistant attributes are omitted. Review exported files before sharing them publicly. This is a snapshot, not historical logs.

### Improved
- **Live controls** ([#309](https://github.com/JohanAlvedal/PumpSteer/pull/309)): clearer On/Off switches for price notifications, Ohmigo output and Relay Guard, with immediate pending indicators, no duplicate clicks, explicit failures/timeouts and confirmed states only after Home Assistant reports the change. Relay Guard's activation confirmation remains in place.
- **CI reliability** ([#310](https://github.com/JohanAlvedal/PumpSteer/pull/310)): run the Python 3.12–3.14 matrix on main, verify the existing frontend smoke tests actually execute and keep Node.js available in CI.

### Safety and compatibility
- Ohmigo Relay Guard now watches the **selected active outdoor source** through an in-flight temperature write and the configured indoor sensor mix. Unrelated standby outdoor updates do not block Relay Guard ACTIVE; changes or loss of the selected source still invalidate the write. This change is covered by targeted regression tests.
- Primary/backup configuration validation permits a healthy backup during a temporary primary outage but rejects invalid, missing, duplicate or unsupported backup sensor configurations.
- No intentional changes to the PI calculation, electricity price optimization or thermal prediction control decisions. Thermal shadow predictions remain diagnostic-only.
- This is a beta release. Test carefully, particularly on installations with physical Ohmigo/Relay Guard outputs; automated checks do not replace hardware validation. Restart Home Assistant after upgrading.
- Release tag must match the source version exactly: `v2.3.1-beta.2`.

---

## [2.3.1-beta.1] — Guided settings, weighted sensors and thermal diagnostics (Pre-release)

### Added
- **Guided settings in the built-in PumpSteer panel** ([#304](https://github.com/JohanAlvedal/PumpSteer/pull/304), [#305](https://github.com/JohanAlvedal/PumpSteer/pull/305)): administrators can edit all 21 existing integration option fields from grouped, explained sections. The traditional Home Assistant Configure dialog remains available.
- Sensor selection lists suggest matching Home Assistant entity types only: indoor/outdoor temperature sensors, electricity price sources, weather entities and Ohmigo number/switch entities. Selection badges show compatible, incomplete/unavailable or invalid sources. **A valid price source badge does not prove that the entire price-day slot list is correct**; the runtime price-slot validator still makes that decision.
- Admin-only saving uses typed validation, field allowlisting and concurrent-edit checks; unrelated and future config-entry options are preserved. Sensitive physical-output settings remain subject to the existing control and hardware safety checks.
- Up to **three weighted indoor temperature sensors** ([#299](https://github.com/JohanAlvedal/PumpSteer/pull/299)), with automatic proportional reweighting when optional sensors become unavailable, mixed-unit conversion to Celsius and safe handling of sensor mix changes during updates.
- Separate read-only **Diagnostics / Debug** page in the built-in panel with mode, live state, input/price/thermal data and expandable sensor attributes. This is separate from any custom Lovelace debug card.
- Diagnostic-only thermal shadow predictions at 60, 120 and 180 minutes ([#303](https://github.com/JohanAlvedal/PumpSteer/pull/303)); no changes to heat-pump control from these predictions.

### Fixed and improved
- Improved restoration and validity handling for learned thermal-model data and alignment of Ohmigo regression checks ([#301](https://github.com/JohanAlvedal/PumpSteer/pull/301)).
- Refined thermal confidence and validation requirements to avoid misleadingly high confidence on tiny temperature drops ([#298](https://github.com/JohanAlvedal/PumpSteer/pull/298)).
- Panel configuration regression tests, input-domain checks and compatibility with integer notification cooldown values stored by older installations.

### Fixed
- Thermal confidence is now judged against the size of the drops being predicted, not a fixed 1 °C. A house that barely cools during braking could previously show over 90 % confidence while the prediction error was twice the actual drop. The validation score is now `1 − MAE / mean actual drop` (scale never below the 0.1 °C sensor resolution), and confidence is capped between 50 % and 100 % by that score.
- Predictions are only validated against sessions of at least 60 minutes with an actual drop of at least 0.1 °C (or a predicted drop of at least 0.3 °C). Shorter sessions still count as learning sessions but mostly measure sensor quantization.

### Added
- `thermal_expected_drop_c_per_hour` (k × (indoor − outdoor) right now), `thermal_relative_prediction_error` and `thermal_validation_mean_drop_c` attributes on `sensor.pumpsteer`.

### Compatibility
- Thermal Learning remains diagnostic only; PI, pricing and relay decisions are unchanged.
- Stored prediction MAE from before this update has no recorded mean drop and is judged on the 0.1 °C sensor scale until new long sessions are validated, so confidence may drop after upgrading.
- Thermal model constants changed: a full Home Assistant restart is required, not just a reload.

### Pre-release / compatibility notes
- **Test release** for Home Assistant installations; verify sensor selections, configuration persistence, saved settings and Ohmigo/Relay Guard behavior before use in normal operation.
- Settings are stored in Home Assistant's existing config-entry options; `settings.py` remains a static source configuration file.
- The optional backup outdoor temperature sensor from [#300](https://github.com/JohanAlvedal/PumpSteer/pull/300) is **not** included.
- The modeled thermal diagnostics remain observational; PI control, price decision logic and physical output safety semantics are not intentionally changed by the new panel.
- Restart Home Assistant after upgrading. The release tag must match the integration version exactly: `v2.3.1-beta.1`.

---

## [2.3.0] — Built-in sidebar panel

### Added
- Optional sidebar panel (`show_panel` option, off by default): live status,
  24 h price plan with expected action per slot, plain-language mode
  explanation, comfort history chart, settings with help texts, and a savings
  chart. Turning on holiday mode from the panel asks for confirmation and can
  schedule a start/end period.
- `sensor.pumpsteer_estimated_savings` (**beta**): observational estimate of
  the value of shifting heat between price periods (`savings_kwh_per_c_hour`
  option). Never affects control; carries `beta: true` and can be disabled
  like any entity.
- `price_offset_c`, `price_reference` and `price_plan` attributes on
  `sensor.pumpsteer` (`price_plan` is excluded from the recorder).

### Changed
- `manifest.json` now depends on `frontend`, `http`, `panel_custom` and
  `websocket_api` (needed to serve the panel). These are core Home Assistant
  components and load regardless of whether the panel is enabled.

---

## [2.2.9] — Brake survives restarts and short sensor dropouts

### Fixed
- A restart, integration reload or brief sensor dropout no longer wipes the brake. Short safe-mode outages (up to 30 minutes since the last regular output) now keep the PI integral and brake/preheat ramps instead of resetting them, so a restart during an expensive period continues the restored brake instead of ramping in from zero (the fake outdoor temperature previously dropped from full brake to the plain PI value). The PI clock restarts so the outage is not integrated. Longer outages and large clock jumps reset as before. The safe-mode `controller_state` attribute shows `held` or `reset`.

### Compatibility
- No configuration or entity changes. Restart Home Assistant after updating. The first restart after updating uses the brake timestamp from 2.2.8 as a fallback; from then on the time of the last regular output is stored.

---

## [2.2.8] — Fewer false preheats and inertia-aware short-dip bridge

### Changed
- `sensor.pumpsteer_thermal_outlook` no longer reports `preheat` through most of the heating season. `preheat_worthwhile` now also requires the forecast to drop at least 2 °C below the current temperature within 12 hours; steady cold alone gives `idle`. `preheat_strength` scales with the size of that drop (full strength at 6 °C) instead of the distance to the summer threshold, which saturated at 1.0 on every winter night.
- New attribute `expected_drop_c` on `sensor.pumpsteer_thermal_outlook`.
- The short-dip bridge window now scales with Brake Ramp Time (house inertia): `max(BRAKE_HOLD_MINUTES, ramp_in + ramp_out)`. Heavy houses no longer drop the brake (or let preheat take over) during a cheap gap shorter than one full ramp-out + ramp-in. No change at the default value 2.0 (window stays 30 min). The `bridge_limit_minutes` attribute shows the effective window.

### Compatibility
- Affects preheat-boost (block 5b) only when `switch.pumpsteer_preheat_boost` is on: boost now fires only before expensive periods with a coming temperature drop. This part does not change braking or pre-brake.
- Bridge window: no change at Brake Ramp Time ≤ 2.5. Higher values hold the brake across longer cheap gaps (e.g. 54 min at 6.0). No configuration or entity changes. Restart Home Assistant after updating, as for any PumpSteer update.

---

## [2.2.7] — Change-only temperature sensors no longer stuck in safe mode

### Fixed
- Safe mode with "Missing sensors" although both temperature sensors had valid values ([#290](https://github.com/JohanAlvedal/PumpSteer/issues/290)). Since 2.2.4 (#279) a temperature was only accepted if it was reported after PumpSteer started. Sensors that only report when the value changes (many BLE and some Zigbee thermometers) could keep PumpSteer in safe mode for hours after every restart or reload.
  - Reloading the integration while Home Assistant is running now uses the current sensor values directly.
  - After a Home Assistant restart, the requirement for a new report is released after 5 minutes (`STARTUP_REPORT_GRACE_MINUTES`). Sensors that report earlier are accepted immediately, as before.
  - Values marked `restored`, invalid values and reports dated in the future (clock moved backwards) are still rejected.

### Compatibility
- No configuration or entity changes. Restart Home Assistant after updating, as for any PumpSteer update. If you patched `sensor.py` locally for this problem, the update replaces that patch.

---

## [2.2.6] — Correct version metadata and Marketplace readiness

### Fixed
- The 2.2.5 release was tagged before its version bump, so it reported itself as 2.2.4 (device software version and manifest), its changelog entry was missing and no release ZIP was attached. 2.2.6 contains the same code as 2.2.5 with correct version metadata. If you run 2.2.5, update to get the correct version shown.

### Added / improved
- Installation and dashboard docs cover the Home Assistant Marketplace, which replaces HACS from Home Assistant 2026.11. Existing installations move over automatically; no action is needed.
- Release validation now also checks the changelog, the version format and `hacs.json`, and a release that fails validation is reverted to draft automatically.

### Compatibility
- No control-logic, configuration or entity changes. Restart Home Assistant after updating, as for any PumpSteer update.

---

## [2.2.5] — Thermal-learning accuracy, price-data robustness and input sensors

### Fixed
- Thermal Learning no longer biases k upwards: flat and slightly rising rate samples are kept, since rejecting them with a 0.1 °C sensor retained only downward noise. The lower plausible k bound is reduced to 0.001 because braking throttles rather than stops the heat pump.
- A fitted k is now validated before it is replaced: refitting happens only after 3 validated sessions with a mean absolute error above 0.3 °C. Previously every brake phase refitted and discarded the validation it had just made, so validated sessions could never accumulate.
- A flat session counts as validation when the model predicted at least 0.3 °C drop.
- Thermal confidence is capped at 50 % until at least one prediction has been validated.
- The last prediction error and last-session diagnostics are restored after a restart.
- On the October DST change, Nord Pool sorts the repeated hour by local wall-clock time. Timestamped prices are now ordered by UTC start before validation, so the 25-hour day no longer forces safe mode all day. Gaps, duplicates and naive timestamps are still rejected.
- Just after midnight, if the price sensor has not rolled over yet but its timestamped "tomorrow" list already covers today, those slots are used instead of entering safe mode.

### Added / improved
- Expose the qualified indoor and outdoor control inputs as read-only temperature sensors on the PumpSteer device, with English and Swedish translations. The main sensor is labelled Control temperature; its unique ID and entity ID are unchanged.

### Compatibility
- Thermal Learning remains diagnostic only; PI, pricing and relay decisions are unchanged.
- Thermal confidence drops to at most 50 % after upgrading until a session has been validated.
- Thermal model constants changed: a full Home Assistant restart is required, not just a reload.

---

## [2.2.4] — Thermal-learning reliability and control safety

### Fixed
- Reject invalid or stale temperature inputs at startup, during control updates and before sending outputs.
- Renew Ohmigo ACTIVE only following a validated temperature write, preserving hardware safety behavior.
- Preserve electricity-price slot identity across malformed data and daylight-saving transitions.
- End stale brake state when preheat takes over and use elapsed time for preheat ramp progression.
- Reset old prediction errors, validation counts and last-session diagnostics after a successful thermal-model refit; retain historical learning-session counts.

### Added
- Stable-braking Thermal Learning confidence, validation sessions, model-quality diagnostics and restart restoration.
- Regression tests for successful refits, unsuccessful fits and restored validation metrics.

### Compatibility
- Thermal Learning remains diagnostic only; PI, pricing and relay decisions are unchanged.
- Source version 2.2.4 is prepared here; publishing a matching release tag is a separate step.

---

## [2.2.3] — Controller reliability and notification settings

### Added / improved
- Include the actual current-slot electricity price in preheating notifications too, using the same PumpSteer state snapshot introduced in 2.2.2.
- Correct the preheating message so it does not claim the current price is always cheap.
- Add opt-in price-notification levels (all, braking only, none) and independent per-mode repeat cooldowns (0, 30, 60 or 120 minutes). The existing Notifications switch remains the master control.
- Keep legacy defaults (all alerts, no cooldown), leave heat control and Relay Guard untouched, and keep holiday notifications separate.

---

## [2.2.2] — Price-aware braking notifications

### Added
- Braking notifications include the exact current-slot electricity price from the same parsed price snapshot and slot index used by PumpSteer's control decision.
- The main PumpSteer sensor exposes `current_price` and `current_price_unit` for diagnostics.

### Safety / compatibility
- Missing, invalid or non-finite price values keep the existing braking notification unchanged.
- Preheating notifications are unchanged.
- PI, price classification, braking and thermal-control behavior are unchanged.

---

## [2.2.1] — Brake-hold observability & Ohmigo Relay Guard

### Added
- Explicit `brake_hold` mode while bridging a short non-expensive gap between expensive price periods.
- `BRIDGE_SHORT_DIP_START` and `BRIDGE_SHORT_DIP_END` transition logging without repeated start events.
- Optional **Ohmigo Relay Guard** for installations with a physical Active/Bypass relay.
- Separate restorable Relay Guard switch with diagnostics for relay state, Push state, attempts and last recovery/failure timestamps.

### Relay Guard behavior
- Existing behavior is unchanged when no relay is configured.
- Recovery requires Relay Guard armed, Ohmigo Push explicitly on, and the configured relay explicitly off.
- `unknown`, `unavailable` or missing relay state never causes a relay command.
- Ohmigo Push off inhibits recovery without changing the relay.
- `safe_mode` does not by itself disable Relay Guard.
- Recovery uses a stabilization delay, at most three attempts and actual relay-state verification.
- State changes, Home Assistant startup and a five-minute safety check can trigger evaluation.
- Overlapping recovery sequences are suppressed.

---

## [2.2.0] — Comfort-aware thermal & price control

### Added / changed
- Pre-brake respects the same comfort floor as active price braking.
- PumpSteer does not start pre-brake below the comfort floor and releases an existing pre-brake ramp when the floor is crossed.
- Short price dips are bridged only when the next expensive period starts within the configured `brake_hold_minutes` window.
- Weather forecast no longer decides short-dip bridging; bridging is a price-gap decision.
- The brake factor is held constant during a bridged dip instead of continuing to ramp upward.
- Longer non-expensive gaps start ramping the brake out immediately.
- ThermalOutlook now gates preheat when available; the simpler cold-forecast check is used only as fallback.
- `preheat_strength` scales the preheat boost.
- Saving-level-based preheat headroom: 0.3 / 0.5 / 0.7 / 1.0 / 1.5 °C for levels 1–5.
- Preheat boost tapers above target and reaches zero at `target + headroom`.
- Added `preheat_headroom_c`, `preheat_ceiling_c` and `preheat_headroom_factor` diagnostics.
- ThermalModel fitting is performed after a completed braking phase when at least 20 valid samples have accumulated; the fitted model remains diagnostic and does not directly control brake depth.
- Electricity price slot indexing correctly handles DST transitions, including the repeated autumn hour and shortened spring day.

### Control philosophy
- PI remains the primary comfort loop.
- Price and forecast logic remain overlays.
- ThermalModel does not override the comfort floor or directly control the state machine.

---

## [2.1.4] — Ohmigo watchdog keepalive

### Fixed
- Ohmigo now receives a keepalive resend when the configured push interval is due even if the requested setpoint remains within the 0.2 °C hysteresis.
- Prevents the Ohmigo watchdog from entering Bypass while PumpSteer's normal output path is healthy and Ohmigo Push is enabled.
- Keepalive resends are DEBUG-only and do not create extra Logbook entries.
- Fixed Home Assistant translation parsing errors caused by literal Jinja braces in Generic Output help text.

### Maintenance
- Synchronized manifest, internal version constant, and version regression test to 2.1.4.
- Updated English and Swedish Ohmigo help text for keepalive behavior.

---

## [2.1.1] — Release hardening & beta output support

### Fixed
- Corrected HACS repository structure.
- Removed misplaced integration-level `hacs.json`.
- Updated manifest version to `2.1.1`.
- Improved CI validation with HACS, HASSFest, Ruff and Pytest.

### Improved
- Improved PumpSteer logging and telemetry.
- Improved notification handling.
- Improved Ohmigo push handling.
- Expanded documentation, installation guide, dashboard examples, tuning and troubleshooting.
- Improved internal architecture cleanup and maintainability.

### Added
- Experimental generic Modbus output support.
- PumpSteer can now push fake outdoor temperature directly via Home Assistant services.
- Adds groundwork for native non-Ohmigo output targets.
- Initial testing performed with Thermia Genesis / Calibra heat pumps.

---

## Beta feature: Thermia Genesis / Modbus output

PumpSteer 2.1.1 introduces experimental support for direct Modbus-based fake outdoor temperature control.

This allows compatible heat pumps to receive PumpSteer's calculated fake outdoor temperature without requiring Ohmigo hardware.

---

## [2.1.0] — Observability & Architecture

### Added
- **`sensor.pumpsteer_thermal_outlook`** — new sensor exposing PumpSteer's internal
  forecast analysis: preheat worthwhile, preheat strength, warming/cooling trends,
  night min / day max temperature, precool risk, and effective wind-chill temperature.
  Primarily diagnostic in 2.1.0 — does not yet replace core preheat logic.
- **`switch.pumpsteer_preheat_boost`** — preheat boost is now a proper dashboard switch.
  Previously only configurable via the options flow. Existing state is preserved across
  upgrades via RestoreEntity.
- **`ThermalModel`** in `thermal_model.py` — passively collects indoor cooling rate
  samples during braking periods. Foundation for future brake safety prediction.
  `fit()` is not yet called; this is passive collection only.

### Changed
- `forecast.py` refactored — cleaner weather analysis, better separation between
  forecast retrieval and thermal analysis. `ThermalOutlook` dataclass introduced.
- `thermal_model.py` introduced as a separate module for thermal regression logic.
- `ThermalOutlookSensor` suppresses `preheat_worthwhile` when
  `indoor_temp >= target_temperature` to avoid unnecessary preheat signals.
- Internal cleanup for maintainability and future extensibility.

### Notes
- No migration required. Fully backward compatible with 2.0.x.
- All new features are additive — existing behavior is unchanged.
- `ThermalModel.fit()` is identified as a future improvement; not called in 2.1.0.

---

## [2.0.x] — Stability & Hardening

### Fixed (across 2.0.x patch releases)
- Brake ramp `dt` now capped at 60 seconds per step — prevents large ramp jumps
  after HA restarts or long gaps between polling cycles.
- Midnight grace window (00:00–00:15) prevents stale price threshold caching before
  Nordpool delivers fresh data.
- P80 guard: if P80 for the day is below `ABSOLUTE_CHEAP_LIMIT`, all slots are
  classified as cheap — no braking on days when electricity is universally cheap.
- `_forecast_is_cold()` result correctly isolated from `bridge_short_dip` path.
- `ramp_in` computed against `PRICE_EXPENSIVE` when `upcoming=True` to ensure correct
  ramp duration regardless of intermediate price categories.

---

## [2.0.0] — The Big Rewrite

### Added
- **PI controller** as the primary control loop with integral windup protection
  (`PID_INTEGRAL_CLAMP`). Integral is frozen (not decayed or reset) during braking.
- **Smooth brake ramping** — `brake_factor` ramps in and out over configurable minutes.
  No hard steps.
- **P30/P80 price classification** with per-day caching. Prevents mid-slot
  reclassification from releasing the brake unexpectedly.
- **Pre-brake (block 5a)** — pure price signal, starts ramp before the expensive slot.
  Independent of forecast availability.
- **Preheat-boost (block 5b)** — forecast-gated, boosts heating before expensive
  periods when weather is cold.
- **`pre_braking` mode** — separate from `preheating` for unambiguous logging and
  dashboard state.
- **Comfort floor** per aggressiveness level — brake releases automatically when
  indoor temperature drops too far.
- **Brake hold time** — prevents oscillation during short cheap dips within a longer
  expensive block.
- **Summer mode** — passes through real outdoor temperature when outdoor temp exceeds
  threshold. Highest-priority check.
- **Safe mode** — passes through real outdoor temperature when any required sensor is
  missing or invalid.
- **Holiday mode** — lower target (16 °C default), same PI/braking logic. Scheduled
  via datetime helpers.
- **Ohmigo integration** — pushes fake temp to Ohmigo WiFi controller with hysteresis
  and rate limiting.
- **Notification system** — push alerts on mode transitions (braking / preheating).
- **HA 2026.2+ compatibility** — uses `weather.get_forecasts` service call instead of
  deprecated `state_attr(..., 'forecast')`.
- **Peak filter** — ignores expensive price spikes shorter than
  `PEAK_FILTER_MIN_DURATION_MINUTES` (default 30 min).

### Removed
- Machine learning features from v1.x
- `very_cheap`, `extreme` price categories — replaced with `cheap`, `normal`, `expensive`
- All cloud dependencies

### Breaking changes from 1.x
- All entity IDs renamed
- Price categories changed
- Options flow rebuilt
- Automations referencing old entities must be updated

---

## [1.x] — Legacy

Version 1.x used heuristic control with ML features and cloud-optional components.
No longer supported. See the [Installation Guide](INSTALLATION#updating-pumpsteer)
for migration instructions.
