# PumpSteer – arbetsstatus

## Valid temperature reports and restart stability — follow-up to PR #322

2026-12-19 · `fix/valid-temperature-reports` (PR against `develop`)

- The reported four 27-second dropouts align with the configured three-minute
  Ohmigo cadence. A simulation of the user's 3:1 source weighting reproduces
  the failure with a valid 0.12 °C aggregate change during the number write.
  The actual contributing source at the reported timestamps is not proven.
- Audit of both #322 commits and temperature/Relay Guard changes #279/#280,
  weighted indoor #299 and backup outdoor #300 found that a numeric mismatch
  and a genuinely invalid source were treated identically. Ten new cases
  failed before the fix, including repeated preheat/price dropouts.
- Refresh the qualified input snapshot after price/forecast awaits; do not
  use old data in comfort-floor or price decisions. During dispatch retain
  the 0.1 °C threshold for stale-command authorization, but preserve mode,
  numeric output, price attributes and regulator memory on valid drift.
  Report `updated_during_dispatch` and an unverified receiver. Real
  invalidation remains sticky even after drift, and no interrupted command
  can obtain a new grant. No changes to Ohmigo/Relay Guard code, output
  intervals, failback, comfort limits, price policy or PI gains.
- Review also reproduced a 1.0 °C restart kick with optional Kd=2 and a
  restored integral. Owner approved the targeted correction: establish the
  derivative baseline on the first qualified step after restore, retaining
  all normal derivative behavior. Default Kd=0 is unaffected.
- Verified 1,431 offline tests, Ruff 0.15.8 lint/format, Node syntax and panel
  render checks, version validation, and 720 identical stable-input control
  cycles before #322, after #322 and with the numeric-report fix (all five
  exercised operating modes; PI integral and both ramps identical).
- Seven scenarios passed in isolated real Home Assistant Core 2026.10.1:
  full 60-second startup delay, service failure, genuine source loss,
  valid report during awaited number write, no stale ACTIVE grant and
  clean-write recovery. Synthetic services and sources only; physical
  receiver behavior and the actual installation remain unverified.
- No version bump, production deployment or release. Verify GitHub CI matrix,
  then owner approval for merge and a separate installation/restart test
  before any 2.4.0 release.

## Startup and temperature-input stability regression

2026-12-19 · `fix/startup-temperature-stability` (PR against `develop`)

- Reproduced the reported false Safe Mode in six cases (0.01–0.05 °C
  temperature updates during price/forecast awaits or output dispatch) and
  the premature control start in a seventh test. All seven failed on
  `develop` before the fix.
- Wait 60 seconds after HA starts, publishing a distinct `starting` status
  without output; retry missing temperature inputs every 15 seconds and
  cancel the retry on qualification or unload. Integration reload while HA
  is running remains immediate. Current non-restored change-only inputs
  qualify when the delay ends; restored, invalid and unavailable readings
  remain rejected.
- Allow up to 0.1 °C drift from the same valid source mix and refresh the
  qualified snapshot before control. Reject actual source loss even when a
  weighted outdoor average would stay unchanged. Log mismatch details at
  debug level. Keep the existing safety behavior for larger changes,
  configuration changes, and the Relay Guard's separate Active permission.
- PI, price/brake/preheat logic, output intervals, watchdog, configuration,
  and storage keys are unchanged. No version bump, release or production
  deployment; the planned 2.4.0 release remains a separate decision.
- Verification: 1404 offline pytest cases passed on Python 3.12; Ruff
  0.15.8 lint and format, Node syntax and version validation passed. The
  real-Core probe was updated for the delay but not run; physical equipment
  and the GitHub Python matrix still require verification.
- Next decision: review the PR, confirm all CI checks, then owner approval
  before merging into `develop` or deploying to physical equipment.

## Restart control memory and observable Safe Mode (PR #322 follow-up)

2026-12-19 · `fix/startup-temperature-stability`

- Reproduced loss of PI integral and preheat ramp across a restart, a missing
  indoor sensor during forecast preparation discarding a still-valid outdoor
  reading, and unavailable virtual temperature hiding controller status.
- Persist bounded PI/preheat state and previous aggressiveness alongside
  existing brake history. A matching legacy regular-control snapshot can
  recover PI diagnostics on upgrade. Preserve the 30-minute hold window;
  invalid values, expired memory and backwards clocks cannot restore old
  control corrections. A simulated restart with a -5.8 °C integral now keeps
  the same virtual temperature after the 60-second startup delay.
- Requalify outdoor input before sending passthrough when calculation is
  interrupted before dispatch; keep receiver state unverified, normal output
  intervals, failback hysteresis and partial-dispatch/Relay Guard safeguards.
- Add an independent controller status entity and use it in the panel,
  debug export and sample templates. Existing configured templates are not
  automatically changed.
- Verification: 1415 offline pytest cases passed on Python 3.12; Ruff lint
  and format, Node syntax and panel/WaterSteer render checks, and version
  validation passed. GitHub CI matrix and owner review are required before
  merge. No physical receiver test, version bump, release or deployment.

## 2.4.0 final release review

2026-12-19 · `docs/final-release-notes-2.4.0` (PR against `develop`, feature freeze)

- Breaking-changes review of `develop` (9f4cf27) against `v2.3.0`: only breaking change is the Home Assistant minimum 2026.1.0. Option keys and defaults, entity IDs, unique IDs, `MODE_*` values, existing attributes, storage keys, manifest dependencies and GOS/Modbus are unchanged; `control.py` is unchanged. WebSocket commands are new and panel-only.
- Behavioral changes added to the changelog: Ohmigo value rounding 0.5 °C → 0.1 °C (5630f54, matches the documented 0.1 °C resolution; hysteresis unchanged), Relay Guard active-source tracking, possibly lower thermal confidence after upgrade, Safe Mode text listing outdoor sources, WaterSteer-only option changes restart only WaterSteer.
- Final GitHub/HACS release notes in `release-notes/v2.4.0.md` (10 sections; WaterSteer experimental, not verified physical control, savings not measured; not-yet-implemented items listed separately from features).
- Verification: 1392 pytest, Ruff 0.15.8 check/format, `node --check`, panel and WaterSteer Node checks, Jekyll build, `check_version.py`. Version bump simulated in a scratch worktree (manifest + `PUMPSTEER_VERSION` 2.4.0, `[Unreleased]` → `[2.4.0]`): `check_version.py` and `--tag v2.4.0` pass, wrong tag fails, `test_release_version.py` passes. Discarded; version still `2.3.1-beta.4`.
- No code, control logic, limits, entity IDs, storage keys or learning data changed. No tag, release or merge to `main`.
- Next decision: owner approval of the release notes, then the separately approved release sequence (version bump PR → `develop` → `main` → tag `v2.4.0` → publish).

## 2.4.0 documentation and release review

2026-12-19 · `docs/release-2.4.0` (PR against `develop`, feature freeze)

- Panel: static WaterSteer safety and responsibility card (sv/en) on the WaterSteer tab and above the Settings → WaterSteer form. No confirmation dialog, setting, storage key or activation step. Checked in light/dark and desktop/mobile in a browser harness (not a real Home Assistant).
- Docs: new `docs/WATERSTEER.md`; README, index, Installation, Configuration, Dashboard, Troubleshooting, Architecture, Roadmap, Changelog (2.4.0 draft) and Decisions (safety information, adaptive learning principles with a status review) updated against `develop`.
- No change to control logic, WaterSteer decisions, safety limits, entity IDs, storage keys or learning data. Version still `2.3.1-beta.4`; no tag or release.
- Open findings reported to the owner: `hacs.json` minimum 2024.4.0 vs code needing 2024.11; incomplete `translations/sv.json` (Swedish setup/options dialog mostly English) next to an unused `se.json`; `DEFAULT_SUMMER_THRESHOLD` 18 vs entity default 17; Lovelace example entities not created by `packages.yaml`; panel screenshots in docs missing.
- Owner review follow-up (same PR): Home Assistant minimum raised to 2026.1.0 in `hacs.json` and docs (all 45 modules import against homeassistant 2026.1.0; used APIs present); `sv.json` completed from `se.json` (existing values identical and kept), missing weather/tomorrow-price labels and `invalid_domain`/`unknown` errors added in sv/en/strings, `tests/test_translations.py` builds the real dialog schemas; `se.json` left unchanged (removal proposed after 2.4.0); Lovelace example fixed; summer threshold initial value vs fallback documented and added to the roadmap; WaterSteer guide extended (field-test price window, removed entities, no guarantee/no wiring instruction).
- Found while documenting: Thermal Outlook reads `summer_threshold` only from options (fallback 18 °C), not from the number entity. Reported, not changed.
- Next decision: owner's final approval before merge into `develop`; release approval for 2.4.0.

## WaterSteer stage 1: separate settings (PR #317)

2026-12-17 · `feat/watersteer-settings` (draft PR #317 against `develop`)

- Panel: Settings → WaterSteer (administrators) holds the WaterSteer form with its own Save/Cancel; the WaterSteer tab shows status, plan and history for the saved configuration and links to the settings. Sensors & Connections no longer saves WaterSteer fields. Drafts, searchable entity pickers, free editing and theme support unchanged.
- Backend: `pumpsteer/hot_water/config/get|save` (admin, allowlist of six fields, `expected` conflict check, existing WaterSteer validation); `pumpsteer/config/save` limited to PumpSteer's 25 fields. Both are synchronous callbacks, so read-check-write is atomic.
- Options dialog: three-way merge against the values it showed; a field changed in both places gives `concurrent_change` (sv/en); options it does not show are kept.
- No change to control or WaterSteer decision logic, entity IDs, storage keys or learning data. No release or version change.
- Tests: new `tests/test_watersteer_settings_save.py`, updated panel/frontend tests. 1373 passed, ruff 0.15.8 clean.
- Owner review follow-up: the options dialog compared against a form without WaterSteer's fields when WaterSteer was disabled, so fields added after enabling it (or a disable from the panel while the dialog was open) caused a false `concurrent_change`, and an identical change in both places was a conflict. Reproduced with the real dialog schema and fixed; 6 regression tests with the real `_schema` (also checked locally with real voluptuous). HA lifecycle verified: no `await` between the conflict check and `async_update_entry`. 1379 passed, ruff clean.
- Next decision: owner review of stage 1 before merge into `develop`. Stages 2–5 (limits, feedback, monitoring with `binary_sensor.pumpsteer_dhw_deviation`, notifications) follow as separate PRs, see `docs/DECISIONS.md` → "WaterSteer settings, limits, feedback and notifications".

## Branch strategy: `develop` and smaller pull requests

2026-12-17 · `develop`, `feat/watersteer-settings`

- Created `develop` from `main` at `61a1f24` (`main` unchanged).
- PR #314 retargeted from `main` to `develop` and merged with a merge commit: `151c9c0` (parents `61a1f24` and PR head `598c097`, v2.3.1-beta.4). All checks on `598c097` were green (`check (3.12/3.13/3.14)`, Hassfest, HACS, CodeQL, GitGuardian). Four Codex review threads remain unresolved but outdated; the code addresses them (model payloads carry `source_entity`, price slots compared in UTC, unload serialized with the hot water transition lock).
- No release, tag or version change. No branches deleted, no learning data reset.
- Next stage on `feat/watersteer-settings` (draft PR against `develop`): technical analysis only, no implementation before owner approval, of separate WaterSteer settings, configurable temperature limits, physical feedback and notifications.
- Rules recorded in `docs/DECISIONS.md` → "Branch Strategy".
- PR #318 (merged into `develop` as `d2e4cca`): `test.yml` now also runs on push to `develop`. All jobs, Python versions, ruff and frontend checks unchanged; the workflow has read-only permissions and no release or tag steps.

## PR #314 WaterSteer direct ON/OFF control

2026-12-17 · `feat/optional-hot-water-optimization`

- New `hot_water_control_mode` value `direct_on_off` for plain electric water heaters. The existing optimization chain is reused unchanged; `decision.apply_direct_control` turns the final supervised intent into `heating_requested` (active decision, not an inverted block). Block and extra are always off in this mode.
- Fail-safe is ON: fallback, expiry, revoke, errors and every guard or limit reason request heating; only a hold or an idle optimizer reason at or above the normal target turns it off. The lease and the 12 h hold limit apply to OFF.
- `binary_sensor.pumpsteer_dhw_heating_requested` is created only in direct mode (attribute `fail_safe_state: on`) and its registry entry is removed when leaving the mode. Panel: mode option with watchdog/thermostat note, status card shows the heating request.
- `ChargeController.direct`: no self-start/assist, ends at target, 3 h, or 15 min of observed zero heater power; temperature rise alone is not evidence. New persisted keys `direct_start_delays` and `power_idle_since` (old storage restores to empty). Observed production does not cancel a direct hold.
- Tests: new `tests/test_dhw_direct_control.py`, direct cases in `tests/test_dhw_frontend_control_mode.py`. Not yet tested with a real water heater or in a real Home Assistant installation.

## PR #314 WaterSteer control modes: block only and block + extra hot water

2026-12-17 · `feat/optional-hot-water-optimization`

- New option `hot_water_control_mode`: `block_only` (default, unchanged behavior, also for missing or unknown values) and `block_and_extra`, which sets the existing `ChargeController.assist_planned` so price-planned charges the heat pump does not start within its learned start delay get extra hot water. No new optimization logic; proactive FORCE is not included.
- Mode in the options dialog (select), the WaterSteer panel (select with a text warning about the immersion heater), the status sensor attribute `control_mode` and diagnostics `equipment.control_strategy`. A mode change restarts the module; learning and safety storage keys are unchanged.
- Tests: new `tests/test_dhw_control_modes.py` and `tests/test_dhw_frontend_control_mode.py`.

## PR #314 outdoor temperature from the weather entity

2026-12-17 · `feat/optional-hot-water-optimization`

- New optional `outdoor_source_mode` (`sensor` default / `weather` / `weighted`) with `outdoor_sensor_weight` and `outdoor_weather_weight`. Uses the existing `weather_entity`; primary/backup unchanged and used as fallback or as one weighted source. Weather freshness 2 h, −50…+50 °C, °F converted, 2-cycle rejoin. No learning reset; source changes cancel only an active validation session. Relay Guard also watches the weather entity in weather/weighted modes.
- Validation (panel, options flow, legacy sensor editor): weather required in weather/weighted modes, own sensor optional only in weather mode, backup requires primary, weights 0.1–100. Options flow now includes the mode and weights so saving the native dialog keeps them; the outdoor sensor field is optional in its schema and enforced by shared validation.
- Panel: mode selector, suggestion to use the weather temperature on new configuration (no own sensor), read-only preview with shares, calculated value, weather/own difference and heat pump curve note. sv/en, light/dark, mobile/desktop checked in headless Chromium. Not yet tested in a real Home Assistant installation.
- Initial setup dialog also offers the mode, so a new installation can run Weather only without an own outdoor sensor (warning in the field description, panel and options dialog). Default mode keeps the existing requirement.
- Tests: 1281 passed, ruff 0.15.8 clean. Next decision: owner test with real weather data before merge.

## PR #314 per-panel theme picker

2026-12-17 · `feat/optional-hot-water-optimization`

- Theme button at the top right of the panel header: Auto (default, follows Home Assistant), Light, Dark. Applies to the whole panel immediately, stored per browser in `localStorage` (`pumpsteer.theme`), no effect on Home Assistant or other users. Reuses the existing theme variables; a forced mode maps them to Home Assistant's default light/dark palette. Unsaved edits, open dialogs and focus are kept.
- Checked in headless Chromium (sv desktop, en mobile): forced light in dark HA, forced dark in light HA, back to Auto, Escape closes the menu, choice persists after reload, draft kept. Not yet tested in a real Home Assistant installation. No control, learning or safety changes.

## PR #314 settings editing, weighting help and light/dark mode

2026-12-17 · `feat/optional-hot-water-optimization`

- Settings and WaterSteer forms: draft separate from saved values, free editing (empty/partial values, `2,5` and `2.5`), validation of all fields on save with per-field errors and focus on the first one, Cancel restores saved values. Typing no longer rebuilds the form, so focus, caret and edits survive Home Assistant updates; drafts survive Settings/Debug switches and are kept per integration instance. Backend validation is unchanged.
- Sensor fields are searchable pickers (friendly name, entity_id, manual entry and paste, clear, keyboard). A configured but missing or unavailable sensor is never cleared or replaced.
- Indoor sensor weighting has the approved explanation, a redistribution note and a read-only browser preview of weights, effective shares and the calculated temperature. Weighted outdoor temperature is not implemented; it needs separate analysis and approval.
- The whole panel follows Home Assistant's light/dark and custom themes through theme variables (`data-theme` from `hass.themes.darkMode`); hardcoded chart and status colors replaced; SVG colors moved to style so CSS variables resolve.
- Checked in headless Chromium with mocked Home Assistant data: light/dark × desktop/mobile on all tabs, live theme switch with an unsaved edit, and real keyboard/mouse interactions (sv desktop, en mobile). Not yet tested in a real Home Assistant installation. Principles recorded in `docs/DECISIONS.md`.

## PR #314 panel main menu: PumpSteer | WaterSteer | Settings

2026-12-17 · `feat/optional-hot-water-optimization`

- Main menu is now PumpSteer | WaterSteer | Settings, with Settings right-most. Settings has the sub-tabs Sensors & Connections (administrators only, as before) and Debug (all panel users, as before). The whole Debug view, both diagnostics sections and the JSON export moved unchanged under Settings → Debug. A non-administrator opening Settings lands on Debug.
- Presentation only: internal view keys, entity IDs, configuration keys, storage keys, WebSocket commands, control logic and learning are unchanged. Recorded the WaterSteer name and the menu structure in `docs/DECISIONS.md`.
- New Node check `tests/test_panel_frontend_settings_menu.py` covers tab order, sub-tabs per role, Settings click targets and the admin-only guard.

## PR #314 WaterSteer as the visible product name

2026-12-17 · `feat/optional-hot-water-optimization`

- Text-only change approved by Johan: the hot water tab, enable toggle, intro, plan/history chart titles, Debug section, status texts and options-dialog label now name WaterSteer in Swedish and English. Translated entity names for status, confidence, block/extra requests and safety also use WaterSteer.
- Descriptive hot water wording for physical quantities and sensors (tank temperature, production, extra hot water, hygiene, chart lanes, "DHW temperature", "DHW remaining") is unchanged.
- No Python modules, entity IDs, unique IDs, configuration keys, storage keys or WebSocket endpoints changed; entity IDs are set explicitly, so automations are unaffected. Only displayed entity names change.
- Frontend tests that matched the old headings were updated to the new names.

## PR #314 DHW learning persistence across restarts

2026-12-16 · `feat/optional-hot-water-optimization`

- Root cause: Home Assistant does not unload config entries when it stops, so `HotWaterCoordinator.async_shutdown` (the only unconditional safety save) never runs on a restart. The safety store was otherwise written only on a safety or charge transition and could be missing, and `async_initialize` restored the thermal and usage models only when the safety store's `source_entity` matched. Learning was dropped, a 12-hour lockout was set and the first cycle overwrote the stored history.
- Fix: the models are restored on their own `source_entity` provenance, independently of the safety store. The safety state is marked dirty after initialization, so the first full cycle persists it. Lockouts for missing, invalid or mismatched safety data, the restart hold lockout and startup verification are unchanged. No storage format or key changes.
- Installations whose safety store was never written get one conservative 12-hour lockout on the first restart after this change; learning is kept.
- Regression tests cover a restart without shutdown and a missing safety store.

## PR #314 DHW production signal reporting mode

2026-12-16 · `feat/optional-hot-water-optimization`

- New option `hot_water_production_change_driven` (default off, also for existing entries without the key). Off keeps the two-hour production report-age limit. On skips only that limit for sources that report on change; restored, unknown, unavailable, invalid-unit and invalid-value states are still rejected. The diagnostics show `reporting_mode` and a null age limit in change-driven mode.
- Limitation, stated in the UI: change-driven mode relies on the source integration turning the entity unavailable on communication loss. Availability alone does not guarantee communication health; a silently disconnected source keeps its last value, and a stuck "not producing" value can allow a block while the heat pump heats. Learning, price planning, PI and other safeguards are unchanged.
- Next decision: Johan verifies the option with the IVT production sensor in Home Assistant.

## PR #314 DHW diagnostics — Stage 1 pre-push presentation checks

2026-12-16 · `feat/optional-hot-water-optimization`

- Debug no longer implies that hot water is produced because the decision is `heat` or `precharge`. It names the decision, and shows allowed production, requested extra production and observed production as separate rows.
- An optimisation whose control request has expired, or has a missing or unreadable validity time, is shown as an earlier decision, not as a current request; its decision stays visible as history.
- Opened and closed Debug sections keep the user's choice across automatic rebuilds (captured `toggle` events). A 15-second timer re-renders the Debug view, so ages and request validity move without new sensor events. Checked with Node scenarios and in headless Chromium.
- Presentation only; no control logic changed. Full suite and Ruff passed.

## PR #314 DHW diagnostics — Stage 1 complete (item 4 additions, item 5, final check)

2026-12-16 · `feat/optional-hot-water-optimization` · local only, not pushed

- Debug section: calculated decision (arbitration), published decision, requested control, command, read-back, observed production and physical control side by side; missing values say "missing"; an expired request is named; sections are expandable. Price waiting, economic charging in a selected window and preheating before a peak are all shown as optimisation, read from the backend `optimization` field (published intent; `heat` counts only when the guarded horizon chose the price window). A failed refresh or an answer past its five-minute limit is never shown or exported as current.
- The section shows the tank sensor's `last_changed` and `last_reported` ages, heating rate, observations, passive hours and runs, heating cycles and the safety margin as plain rows, and the price source and planner status separately. `requested.kind` only names the requested signal.
- Item 5 attributes: status sensor `decision_stage` and `production_active` (true, false or null); confidence sensor `heating_rate_c_per_hour` (1 dp), `passive_loss_c_per_hour` (learned, 2 dp), `loss_model`, `passive_hours` (1 dp), `passive_segment_count`, `heating_segment_count`, `validation_error_c` (2 dp), `usage_confidence` (data coverage); remaining sensor `margin_source`, `margin_reason`, `usage_adjusted`. All come from the same cycle, are null in a fallback, and are identical for identical inputs. Timestamps, ages, generation and the trace stay in the WebSocket answer. `hold_lockout_reason` is left for Stage 2.
- Verification: 1,232 tests, Ruff 0.15.8 lint and format passed. Differential run against 6ec2b96 (300 scenarios): no difference in decisions, safety or charge state or chart data; only new keys, plus `production_active: null` now written explicitly in fallbacks (it read as null before). The screenshot used real backend diagnostics from the coordinator test harness in headless Chromium, not a live Home Assistant.
- Next: owner review of Stage 1 before any push. Stages 2–4 are not started.

## PR #314 DHW diagnostics — Stage 1, item 4 (Debug view and JSON export)

2026-12-16 · `feat/optional-hot-water-optimization` · local only, not pushed

- The Debug tab has a separate hot water section, shown only when the module is enabled in the saved configuration. It reuses the hot water tab's `pumpsteer/hot_water/plan` call and refresh limits; no new WebSocket command or entity.
- It shows the published decision, the stage that decided it and the stage that set the intent, the full decision chain with the changing stage marked, why optimisation is not happening (planner status and reason, confidence limits, rejected inputs, deciding stage), learning and what limits confidence, inputs with report age against their limits, temperature limits and minimum confidence, requested control against command, read-back, observed production and physical control, and the 90-second request validity next to the five-minute diagnostics limit. Every value comes from the backend diagnostics block; the panel derives no decision.
- When there are no diagnostics for the current decision, the panel says why (no data, mismatch, stale). A fallback is shown as "no valid plan".
- The JSON export adds a `hot_water` block with a fresh read of the same command: the diagnostics block, its reason and availability. Source entity IDs are left out, strings pass the existing sanitiser, and another installation's answer is never used.
- Verification: three new Node scenarios, the full suite and Ruff passed. Layout was checked in headless Chromium with mocked data, not in a real Home Assistant installation.

## PR #314 DHW diagnostics — Stage 1, final check of items 1–3

2026-12-16 · `feat/optional-hot-water-optimization` · local only, not pushed

- Two diagnostics faults were reproduced and fixed. A fallback chosen inside `_finalize` (module stopped, absolute hold reached) still showed the replaced calculation as the plan; it is now dropped and named in `discarded_by_finalize`, and `plan_valid` is false for every fallback. Safety and charge state were copied after the storage awaits, so a concurrent change could leak in; they are now deep-copied before the awaits.
- The WebSocket answer binds diagnostics to the published result by object identity and generation, so two results with the same timestamp never mix.
- `selected_window_excludes_peak` is now computed from the selected window and the peak times (None when either is missing). Real planner output for normal and pre-peak windows is covered.
- `stale_reported` is unreachable with the current rules: the order check requires `changed <= reported`. The validation is unchanged; a test documents it.
- `validity` separates the five-minute diagnostics display limit from the 90-second request validity. `limits` (temperature limits, minimum confidence, input report age limits), production and hygiene report ages, `demand_risk` and `output.requested.kind` come straight from the calculation for the Debug view.
- Verification: 1,213 tests, Ruff 0.15.8 lint and format passed. The new regression tests for the two faults fail on c79664d. The differential run against 6ec2b96 still shows no decision difference.

## PR #314 DHW diagnostics — Stage 1, items 1–3

2026-12-15 · `feat/optional-hot-water-optimization` (based on 6ec2b96) · local only, not pushed

- Added `price_plan_reason` to the decision data and the status sensor. It explains why the price planner chose or skipped a window. `price_reason` keeps its meaning (price source status) for existing automations.
- Input validation now also returns a reason (`unavailable`, `restored`, `invalid_unit`, `invalid_value`, `out_of_range`, `missing_timestamp`, `invalid_timestamp`, `stale_changed`, `stale_reported`, `stale`, `invalid_domain`, `not_configured`, `ok`). The old helpers are thin wrappers; reference copies of the previous validation are compared case by case in the tests.
- The `pumpsteer/hot_water/plan` WebSocket answer carries a `diagnostics` block (schema 1) and a `diagnostics_reason`. The block holds inputs, thermal and usage learning, margin, price planning, the 14-step decision trace in code order, `decision_stage`, `intent_stage`, safety and charge state, and the output. It is built from references the calculation already made and is bound to the published decision by generation and decision timestamp. Revoke, expiry, errors, fallback, stale (over five minutes) and mismatch never return old diagnostics. Nothing is recorded by the recorder.
- Overlapping refreshes keep their own calculation; the existing generation check discards the superseded one, so only the published decision gets diagnostics.
- Verification: 1,194 tests, Ruff 0.15.8 lint and format passed. A differential run of 300 random scenarios (12,078 cycles) against 6ec2b96 found no difference in published decisions, safety and charge state or chart snapshots apart from the new `price_plan_reason` key. Every finalized cycle (12,086) had matching, JSON-serializable diagnostics.
- Not in scope yet: frontend Debug tab, export and further sensor attributes (items 4–5). Owner review is required before they start.
- Clarifications recorded for Stage 4 (not implemented): earlier start delays mix autonomous and forced starts and must not be migrated as autonomous; the heat pump start temperature is learned from verified autonomous starts only; `force_cost_factor` must not suggest a verified FORCE cost; proactive FORCE must be economically justified and may run before the heat pump's own start temperature; a directly switched electric heater uses the same optimization engine; ON is not observed heating; a full thermostat cycle is not verified legionella protection; the physical fail-safe must work without Home Assistant, and a normally closed relay alone is not enough; a context id alone does not prove ownership of physical control; commands that restore a safe state must never be blocked by the normal command cap.

## PR #314 hot water tab: stable form and plan/history charts

2026-12-15 · branch `claude/project-thread-fp2m20` (based on `feat/optional-hot-water-optimization` at 1f84211)

- Root cause of the flickering form: `_renderHotWater()` replaced the whole shadow DOM on every Home Assistant state update. A Node regression test reproduced 25 rebuilds for 25 updates. The tab now rebuilds only when its layout or form state changes, patches the status card and charts in place, and restores focus after an intentional rebuild.
- Added the "Hot Water Plan" chart (6/12/24 h) and the "Hot Water History" chart (12/24/48 h). The plan uses a new read-only `pumpsteer/hot_water/plan` WebSocket command that returns a snapshot of the coordinator's latest calculation. The shadow simulation can optionally record its existing 15-minute steps; the result is unchanged. The history uses Home Assistant's `history/history_during_period` without attributes.
- During learning, the plan shows prices, limits and the measured temperature only. No forecast, window or hold is shown until confidence reaches the planner's own minimum. A failed chart snapshot cannot change a decision (tested).
- Local verification: full suite, Ruff 0.15.8 lint and format, Node syntax and the new frontend scenarios passed. Rendering was checked in headless Chromium with mocked data, not in a real Home Assistant installation.
- Review fix: the history chart cache had no age limit of its own and relied on the panel-wide timer. It now refreshes after five minutes while the tab renders, never runs the same request twice, and discards late answers superseded by a range, source or entry change. Two new regression tests failed before the fix.
- Next decision: owner review in a real installation before merging the branch into PR #314.

## PR #314 final advisory field-test review

Both independent findings on 88504fd reproduced before correction. Each
thermal and usage payload now carries its own source identity. Entry unload
invalidates pending startup and shares the options transition lock. The
Swedish panel uses the actual decision explanation for untranslated reasons.
Local verification: 178 DHW tests and 1,108 full-suite tests, Ruff lint and
format, Node syntax and frontend tests passed. Observe the first tank cycles
with all physical DHW outputs disconnected. Owner merge review is pending.


## PR #314 integration with main

Integrated main at 61a1f24, including #312 and #313. Only this status
document conflicted. DHW option changes skip the house sensor update. A
withdrawn advisory decision cannot be republished by an older calculation.
Request expiry is capped at the absolute hold deadline. Shutdown retains the
original tank source identity. ML defaults to disabled.

Local verification on Python 3.14: 176 DHW tests and 1,106 full-suite tests
passed, including all eleven review reproductions. Ruff lint and format,
frontend tests, Node syntax and diff checks passed. Observation without
physical control is the next test stage. Hardware behavior remains untested.


## PR #314 stabilization — Step D source evidence

2026-12-15 · `feat/optional-hot-water-optimization` · local verification

- DHW thermal and usage models now sample the source report timestamp. Reusing the same report cannot create a second observation; a new equal-value report can. Restored model history rejects the same report timestamp. Confidence is no longer inflated by coordinator polling alone.
- Configured production signals require a recent report. Binary entities use `on`/`off`; numeric sensors require W or kW. Unsupported units, restored/unknown/stale states, and a configured unreliable signal cannot support a price hold. No production signal remains a valid configuration. The panel suggests only binary entities and power sensors for this field.
- The four original learning/production reproductions now pass without expected-failure markers. The next step is conservative restored-state validation and a proposed installation profile for temperature limits. Physical DHW service calls remain absent.

## PR #314 stabilization — Step C independent DHW lifecycle

2026-12-15 · `feat/optional-hot-water-optimization` · local verification

- DHW-only option changes now stop and restart only the DHW coordinator and its seven entities. The sensor and binary-sensor platforms retain their add callbacks for later activation. Advisory requests are revoked before entity removal; the old coordinator stops its listeners and polling. Stable unique IDs are reused on reactivation.
- A live-lifecycle regression keeps one house sensor, PI object and integral, house thermal model, input observation map, braking/preheat ramps, and Relay Guard instance across activation, source and hygiene changes, and deactivation. No entry reload or second house platform setup occurs. Targeted Step C verification: 87 passed, 5 expected failures.
- Relay-entity changes still use the existing full-entry reload. DHW option changes do not trigger it. The next step is learning and production-source validation.

## PR #314 stabilization — Step B UTC price planning

2026-12-15 · `feat/optional-hot-water-optimization` · local verification

- DHW price slots, window selection, horizon decisions, and shadow simulation now compare unambiguous UTC instants. Local calendar time remains in usage profiles and display. Both repeated autumn hours and the spring gap are covered for hourly and 15-minute prices, including negative values.
- The three DST reproduction tests now pass without expected-failure markers. Step B targeted verification: 82 passed, 6 expected failures. Ruff lint and diff checks passed; the changed files were formatted. House price logic was read but not modified; its current slot index already uses elapsed timestamp minutes.
- The next step is isolating DHW option changes from the house integration lifecycle. No house control algorithm or physical output was changed.

## PR #314 stabilization — Step A safety chain

2026-12-15 · `feat/optional-hot-water-optimization` · local verification

- Advisory requests now have a 90-second lease with a timer that publishes off without a new calculation. Cancellation, unload and reload revoke requests. Decision and validity timestamps are exposed on request entities.
- Blocking requires a tank value change and source report within two hours. Repeated equal reports cannot extend this trust. An optional hygiene-program signal vetoes blocking when active or unreliable and triggers immediate withdrawal on a state change. Missing protection remains explicitly unverified.
- Short fail-open interruptions retain the original absolute hold start; a longer recovery period permits a new session. Large wall-clock jumps relative to monotonic time cause a 12-hour lockout. These software controls do not replace an independent physical watchdog.
- Step A verification: 99 passed and 9 expected failures in targeted tests; full local suite 1,053 passed and 9 expected failures. Ruff lint/format and JavaScript syntax passed. The next step is UTC price planning. No house control algorithm or physical DHW output was changed.

## PR #314 independent review — findings before stabilization

2026-12-15 · `feat/optional-hot-water-optimization` · no production code changes

- Reproduction tests document DST fallback/spring price-window errors, repeated sampling of one tank report, stale or incorrectly typed production signals, retained block data after coordinator shutdown, whole-entry reload on DHW source changes, 23-hour-old tank data still eligible for blocking, and future-dated restored thermal history. These are marked as expected failures pending an approved fix; the house PI and physical output paths were not modified.
- Local review verification: 1,043 passed and 11 expected failures on Python 3.14.7; Ruff lint and format passed. The new passing test confirms that a replacement house sensor instance starts with an empty PI integral, so a whole-entry reload can reset controller memory.
- The existing safety tests still cover the 12-hour hold limit, restart lockout, corrupt non-finite safety state, coordinator errors, and fail-open missing inputs. Physical crash recovery and the heat pump's hygiene cycle are not guaranteed by the advisory integration.
- The future four-step onboarding decision is recorded in the existing architecture and roadmap. It is not implemented in PR #314.
- The owner approved a bounded stabilization scope for Steps A–F on 2026-12-15. Do not merge or deploy PR #314 on the basis of the earlier green CI alone.

## Optional domestic hot water integration — PR #314

2026-12-14 · `feat/optional-hot-water-optimization` · PumpSteer base `bc1dcb88c89168f162837fd5c3cd928cc103788e` · WaterSteer source `001eec71e4530e17f9d9d1f297e4980188458d71`

- Added an optional, default-off domestic hot water module with independent learning, storage, planning, safety supervision, and a fail-open advisory output. Reused the WaterSteer calculation modules and relevant unit tests. PumpSteer's house controller, PI state, thermal model, Ohmigo outputs, and Relay Guard algorithms were not changed.
- Added a validated price adapter, seven advisory/diagnostic entities, native and panel configuration, a hot water panel tab, and English/Swedish translations. No DHW hardware service calls are made. A 12-hour absolute continuous block limit, restart lockout, stale sensor guard, and fail-open error handling protect the published request.
- Baseline before changes: 908 tests passed on Python 3.14.7; Ruff lint and format passed. Latest local verification: 1,042 tests passed on Python 3.14.7; Ruff lint and format passed; Node syntax passed. PR #314 passed the Python 3.12/3.13/3.14 test matrix, Ruff, frontend checks, Hassfest, HACS validation, and CI & Release checks. No physical equipment or real forecast accuracy has been verified.
- Remaining limitations: an external automation must have an independent hardware watchdog and allow the heat pump's hygiene cycle to proceed. A change-only tank sensor without a report for 24 hours causes fail-open; a periodic heartbeat is needed for longer unchanged periods. Extra hot water is advisory and price-planned extra assist is disabled. Savings are simulation estimates, not measured savings. Active physical control and cross-controller coordination remain outside this PR.
- Next decision: owner review of [PR #314](https://github.com/JohanAlvedal/PumpSteer/pull/314). Merging and physical deployment require separate owner approval.

## Relay Guard — source report clock

A change confined to source_report_clock preserves an otherwise valid write after rechecking the inputs. Other changes still revoke the grant. Offline tests cover dispatch, stabilization and verification. The full suite passed on Python 3.12–3.14. Awaiting review before submission.

## Hourly weather reuse

The two control reads and Thermal Outlook can share one per-entry weather snapshot for up to five minutes. Current outdoor readings and prices remain live. A paired offline day used 288 forecast calls instead of 8,640 with identical outputs for unchanged forecasts. Revisions may reach control up to five minutes later. Full local tests passed on Python 3.12–3.14, including expiry, gaps and fallback. Awaiting maintainer review of the refresh interval.

## PR #300 — Relay Guard source selection

Guarded writes track the selected outdoor sensor and every configured indoor sensor. Standby reports cannot block relay recovery. Tests cover both outdoor roles during dispatch, reconnect and verification, including transient loss of the selected source. Unknown selections retain both outdoor listeners.

## PR #300 — outdoor availability during configuration

Configure and full panel settings accept a live backup during a primary outage. Tests exercise both validators and the panel save payload. Single-source requirements and runtime guards remain unchanged.

## PR #300 — backup outdoor sensor

Updated against ad34014 with weighted indoor inputs and panel settings. Local Python 3.13 passed 891 tests including failback, interrupted writes and shadow interruption. Ruff checks passed. Await PR CI and maintainer review.

## Thermal confidence — mixed validation history

Measured drops now have a separate count across restarts. Earlier errors without drop data retain the sensor-resolution scale. Offline migration and refit regressions and the full suite passed on Python 3.12–3.14. Awaiting review before submission.

## Stage B — diagnostic shadow predictions

2026-12-13 · `feature/thermal-shadow-predictions` · base `aa54c14` · local review pending

- `sensor.pumpsteer` exposes one Recorder-excluded `thermal_shadow` summary. Keys `60`, `120` and `180` report predicted and observed drops, signed error (positive means faster cooling), MAE, bias, unchanged-temperature reference error and MAE, skill, and separate completion, interruption and unavailability counts. Skill is omitted as a numeric result below 0.1 °C mean absolute reference change.
- One forecast set per brake episode starts at the first qualifying observation. Each horizon uses the first qualified reading from its target through two minutes late, inclusive. Gaps over five minutes, invalid time order, loss of eligibility or restart interrupt pending targets only. Early comfort release is reported separately. Only fixed-size scores and episode metadata survive restart. A successful refit starts fresh shadow scores at the next issue.
- Existing hourly weather is frozen at issue. The first step uses current outdoor temperature. Horizons lacking consecutive forecast hours use constant outdoor temperature. Scores describe continued qualified braking and may underrepresent early releases.
- Local verification on Python 3.14.4 passed 813 tests (792 existing, 21 new), Ruff lint and format checks. Simulated cycles produced identical controller states and output requests with diagnostics enabled, disabled, or failing. No physical hardware or production accuracy was verified.
- Next decision: approve Stage B for publication and CI. No control changes or Stage C work.

## Previous baseline

2026-12-13 · `feature/thermal-learning-validation` · basrevision `5630f54`

**Grön testbaslinje.** Thermal K-korrigeringen och Ohmigos uppdaterade testförväntningar är verifierade lokalt. Inga kända testfel blockerar fortsatt arbete med skuggprognoser.

## Verifierat

- [sensor.py](../custom_components/pumpsteer/sensor.py) hoppar över återställning av k vid uttryckligen falsk giltighetsflagga. Diagnostikhistorik och äldre data utan flagga hanteras som tidigare. Aktiv styrning och fysisk utmatning är oförändrade av korrigeringen.
- [Återställningstesterna](../tests/test_thermal_restore.py) passerar i alla fyra fallen, inklusive ogiltigt reservvärde, giltigt k på 0,0123 och 0,05 samt äldre data utan flagga.
- Python 3.14.4 gav **792 godkända och 0 misslyckade**. Ruff check godkändes och Ruff format --check godkände samtliga 58 filer. [Tidigare baslinje och tekniskt underlag](../THERMAL_REVIEW.md).

## Bekräftat designbeslut för Ohmigo

[Temperaturupplösningen 0,1 °C](../custom_components/pumpsteer/ohmigo.py#L175) är avsiktlig och ska behållas. Revision `5630f54` ersatte avrundning till halva grader med en decimal. Sex testfall förväntade fortfarande −3,5 °C vid indata −3,3 °C.

Endast tre förväntade värden ändrades till −3,3 °C i [watchdog-testet](../tests/test_ohmigo_watchdog_safety.py#L306) och [safe mode-testerna](../tests/test_safe_mode_output.py#L100). Alla 67 tester i de två filerna passerade även separat. Kontrollerna av Active-läge, utgångsvärden, separata sändintervall och utebliven utmatning vid ogiltig utetemperatur är kvar. Verifieringen gjordes i testmiljö utan fysisk mottagare.

Relaterade säkerhetskrav finns i [#250 om keepalive](https://github.com/JohanAlvedal/PumpSteer/issues/250) och [#257 om Relay Guard](https://github.com/JohanAlvedal/PumpSteer/issues/257). Fortsatt arbete följer [arkitekturen](ARCHITECTURE.md), [designbesluten](DECISIONS.md) och [befintlig roadmap](ROADMAP.md).
