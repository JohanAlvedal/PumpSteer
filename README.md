# 🔥 PumpSteer – Smart Heat Pump Optimization

PumpSteer is a Home Assistant custom integration that optimizes your heat pump by dynamically adjusting the **virtual outdoor temperature**.

It reduces energy costs during peak price hours while maintaining indoor comfort through intelligent PI-control.

<a href="https://www.buymeacoffee.com/alvjo" target="_blank">
  <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" style="height: 40px !important;width: 200px !important;">
</a>

---

## 📘 Documentation

Full documentation is available at **[johanalvedal.github.io/PumpSteer](https://johanalvedal.github.io/PumpSteer/)**

### 🚀 Getting Started

[![Open your Home Assistant instance and open PumpSteer in HACS / the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JohanAlvedal&repository=PumpSteer&category=integration)

PumpSteer installs from HACS (Home Assistant 2026.10 or older) or the built-in Marketplace (**Settings** → **Marketplace**, Home Assistant 2026.11 or newer).

* **[Installation Guide](https://johanalvedal.github.io/PumpSteer/INSTALLATION)** – Step-by-step setup.
* **[Configuration](https://johanalvedal.github.io/PumpSteer/Configuration)** – Detailed explanation of all integration settings.
* **[Dashboard Setup](https://johanalvedal.github.io/PumpSteer/DASHBOARD)** – The built-in sidebar panel and the provided Lovelace templates.

### 🧠 Deep Dive
* **[System Architecture](https://johanalvedal.github.io/PumpSteer/ARCHITECTURE)** – How the PI-control and state machine works.
* **[Tuning Guide](https://johanalvedal.github.io/PumpSteer/TUNING)** – How to optimize Inertia and Aggressiveness for your home.
* **[Design Decisions](https://johanalvedal.github.io/PumpSteer/DECISIONS)** – The reasoning behind the control strategies.

### 🛠 Support & Future
* **[Troubleshooting](https://johanalvedal.github.io/PumpSteer/TROUBLESHOOTING)** – Common issues and how to fix them.
* **[Changelog](https://johanalvedal.github.io/PumpSteer/CHANGELOG)** – Version history and updates.
* **[Roadmap](https://johanalvedal.github.io/PumpSteer/ROADMAP)** – Planned features and future development.

---

## 🔧 How it works

PumpSteer calculates a **virtual outdoor temperature** based on electricity prices, indoor temperature, and weather forecasts.

It pushes this value to hardware (like an **Ohmigo** device) connected to your heat pump's outdoor sensor input, or to another Home Assistant target through the optional Generic Output System (for example Modbus or MQTT). The heat pump "sees" a different temperature and adjusts its performance accordingly — fully local, without cloud APIs.

An optional sidebar panel shows the current decision, the price plan for the next 24 hours and comfort history.

## Optional hot water optimization

PumpSteer can run an independent domestic hot water planner alongside the house
PI controller. It is off by default. Enable it from the sidebar's **WaterSteer**
tab or the integration options, then select a tank temperature sensor in °C and,
optionally, a signal that indicates hot water production. The planner uses the
existing PumpSteer electricity price sensors. No YAML or `settings.py` edit is
needed. Enabling or changing the module's sensors reloads the integration;
existing house heating settings and controller behavior are retained.

`binary_sensor.pumpsteer_dhw_block_requested` is **on** only when the separate
hot water optimizer's final safety-reviewed decision requests a block. **Off**
means normal hot water production is allowed. This is a request, never proof
that a physical output changed. `binary_sensor.pumpsteer_dhw_extra_requested`
is only a suggestion; extra hot water can engage an immersion heater on some
heat pumps. PumpSteer makes no physical DHW service calls.
The WaterSteer control mode *Heat pump – block and extra hot water* also
suggests extra hot water for planned cheap charges; the default *Heat pump –
block only* keeps the behavior described above.

Without a valid tank temperature, complete current-day prices, sufficient
learning confidence or reliable safety state, blocking is not requested.
The built-in continuous blocking limit is 12 hours, with a recovery lockout.
Each advisory block request expires after 90 seconds unless refreshed; the
entity publishes an off transition on expiry. Tank readings must have a
temperature change and source report within the last two hours. Repeated
reports of an unchanged value alone do not renew blocking eligibility.
Temperature thresholds guide optimization; they do not replace the heat pump's
hygiene or safety functions. An external automation that acts on the block
request must give legionella and manual control priority, treat missing or
unavailable requests as **off**, and use an independent physical timeout or
watchdog. A Home Assistant automation alone cannot release a relay during a
Home Assistant crash. Forecasts and simulated cost comparisons are estimates,
not verified savings or evidence of safe physical operation.
An optional hygiene-program signal can be selected. An active, unavailable or
untrusted configured signal prevents blocking. Without that signal, PumpSteer
cannot verify the hygiene program's state; the advisory request must not be
treated as safe physical control without an independently verified override.

**Direct ON/OFF control (electric water heater).** For a plain electric water
heater without its own smart control, choose the WaterSteer control mode
*Direct ON/OFF control*. WaterSteer then plans when the heater should heat,
from the tank temperature, the learned thermal model, the expected use and the
electricity price, and publishes `binary_sensor.pumpsteer_dhw_heating_requested`.
Block and extra hot water are always off in this mode, and the heating entity
exists only in this mode. The signal is advisory, and its safe state is **on**:
every fallback, expiry, reload or error requests heating so that the heater's
own thermostat decides. Before acting on it:

- Treat `unavailable` or `unknown` as **on**, the opposite of the block request.
- Wire the heater so that it gets power without Home Assistant, for example
  with an independent watchdog relay that falls back to **on** when the
  request stops being refreshed. A normally closed contact alone is not enough.
- Keep the heater's own thermostat, overheating protection, hygiene program and
  other independent safety functions in charge at all times. WaterSteer cannot
  switch them on or off and does not provide legionella protection.
- Prefer the heater's power sensor as the production signal. A charge then ends
  when the power has stayed at zero for 15 minutes; a missing temperature rise
  alone is never taken as proof that the thermostat has switched off.

The reused calculation code and its GPL-3.0 provenance are documented in
[`hot_water/NOTICE.md`](custom_components/pumpsteer/hot_water/NOTICE.md).

---


**First observation run.** In the PumpSteer sidebar, enable Hot water and
select the actual tank probe (°C). Optionally select a production signal
(on/off or power in W/kW) and a binary hygiene-program signal (on = active).
Keep the existing electricity price source. Leave all DHW requests disconnected
from physical outputs. Compare tank readings and report times with the pump,
and record production and hygiene transitions, price periods, the next heating
window, learning status, confidence and decision reason. On the block-request
entity inspect `decision_timestamp` and `valid_until`. A quiet tank sensor
can intentionally pause blocking after two hours. Earlier beta learning files
without a verifiable source are skipped and the tank models learn again.

## ⚠️ Disclaimer

You use this integration at your own risk. Heating is a critical system in your home. Incorrect settings may lead to discomfort or potential damage. Always monitor your system behavior closely after installation.

---

## 🔗 Links
- 📖 [Documentation](https://johanalvedal.github.io/PumpSteer/)
- 🐞 [Report a Bug / Feature Request](https://github.com/JohanAlvedal/PumpSteer/issues)
- 📝 License: AGPL-3.0
- © Johan Älvedal
