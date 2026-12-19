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

PumpSteer requires **Home Assistant 2026.1.0 or later** and installs from HACS (Home Assistant 2026.10 or older) or the built-in Marketplace (**Settings** → **Marketplace**, Home Assistant 2026.11 or newer).

* **[Installation Guide](https://johanalvedal.github.io/PumpSteer/INSTALLATION)** – Step-by-step setup.
* **[Configuration](https://johanalvedal.github.io/PumpSteer/Configuration)** – Detailed explanation of all integration settings.
* **[Dashboard Setup](https://johanalvedal.github.io/PumpSteer/DASHBOARD)** – The built-in sidebar panel and the provided Lovelace templates.
* **[WaterSteer](https://johanalvedal.github.io/PumpSteer/WATERSTEER)** – Optional, experimental hot water optimization (advisory only).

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

PumpSteer reads the outdoor temperature from your own sensor (with an optional backup), from a Home Assistant weather entity, or a weighted combination of both.

It pushes this value to hardware (like an **Ohmigo** device) connected to your heat pump's outdoor sensor input, or to another Home Assistant target through the optional Generic Output System (for example Modbus or MQTT). The heat pump "sees" a different temperature and adjusts its performance accordingly — fully local, without cloud APIs.

An optional sidebar panel shows the current decision, the price plan for the next 24 hours and comfort history.

## 💧 WaterSteer – optional hot water optimization (experimental)

WaterSteer is PumpSteer's optional domestic hot water planner. It is **off by
default** and runs separately from house heating. Enable it in the sidebar
panel under **Settings → WaterSteer** (or in the integration's **Configure**
dialog), select a tank temperature sensor in °C and, optionally, a production
signal and a hygiene-program signal. It reuses PumpSteer's electricity price
sensors; no YAML or `settings.py` edit is needed. Enabling, disabling or
changing WaterSteer restarts only the WaterSteer module.

WaterSteer runs in **Ghost Mode (advisory mode)**: it publishes advisory
signals such as `binary_sensor.pumpsteer_dhw_block_requested` and never makes
physical service calls itself. Each request is valid for 90 seconds. When
data is missing, old or uncertain, WaterSteer allows normal production. The
temperature limits (40/45/50/55 °C) are fixed in this release, and
continuous blocking is limited to 12 hours.

Read the **[WaterSteer guide](https://johanalvedal.github.io/PumpSteer/WATERSTEER)**
before connecting any request to real hardware. It explains the control
modes (including *Direct ON/OFF control* for plain electric water heaters,
whose safe state is **on**), the requirements for external automations,
learning, confidence and the known limitations.

> ⚠️ **Safety and responsibility.** WaterSteer is an experimental hot water
> optimization feature. Faults in software, hardware, temperature sensors,
> communication and external automations can cause unexpected operating
> conditions. Check the hot water temperature, the heat pump's operation and
> any connected control equipment regularly. WaterSteer does not replace the
> heat pump's own safety functions, hygiene program or the manufacturer's
> operating and safety instructions. You use it at your own risk, and it must
> not be regarded as an independent safety system. Ghost Mode means that
> WaterSteer does not perform any physical control itself; external Home
> Assistant automations can still act on its advisory signals and thereby
> affect the heat pump physically. This information is not a guarantee of safe
> physical operation and not an instruction for electrical installation.

> ⚠️ **Säkerhet och ansvar.** WaterSteer är en experimentell funktion för
> varmvattenoptimering. Fel i mjukvara, hårdvara, temperaturgivare,
> kommunikation och externa automationer kan orsaka oväntade
> driftförhållanden. Kontrollera regelbundet varmvattentemperaturen,
> värmepumpens funktion och ansluten styrutrustning. WaterSteer ersätter inte
> värmepumpens ordinarie säkerhetsfunktioner, hygienprogram eller
> tillverkarens drift- och säkerhetsanvisningar. Funktionen används på eget
> ansvar och får inte betraktas som ett självständigt säkerhetssystem. Ghost
> Mode innebär att WaterSteer inte själv utför fysisk styrning; externa Home
> Assistant-automationer kan dock agera på de rådgivande signalerna och därmed
> påverka värmepumpen fysiskt. Informationen är ingen garanti för säker fysisk
> drift och ingen instruktion för elektrisk inkoppling.

The reused calculation code and its GPL-3.0 provenance are documented in
[`hot_water/NOTICE.md`](custom_components/pumpsteer/hot_water/NOTICE.md).

---

## ⚠️ Disclaimer

You use this integration at your own risk. Heating is a critical system in your home. Incorrect settings may lead to discomfort or potential damage. Always monitor your system behavior closely after installation.

---

## 🔗 Links
- 📖 [Documentation](https://johanalvedal.github.io/PumpSteer/)
- 🐞 [Report a Bug / Feature Request](https://github.com/JohanAlvedal/PumpSteer/issues)
- 📝 License: AGPL-3.0
- © Johan Älvedal
