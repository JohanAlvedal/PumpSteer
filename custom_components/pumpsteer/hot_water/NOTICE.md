# WaterSteer source and license

The domestic hot water calculation modules in this directory originate from
[WaterSteer](https://github.com/JohanAlvedal/WaterSteer), revision
`001eec71e4530e17f9d9d1f297e4980188458d71`, by Johan Älvedal.
WaterSteer is licensed under GPL-3.0; the license text is preserved in
[LICENSE](LICENSE). PumpSteer's existing AGPL-3.0 license is unchanged.
GPLv3 section 13 and AGPLv3 section 13 permit this combination while retaining
the respective terms for each part.

The following WaterSteer modules were copied into `hot_water` and adapted only
where the PumpSteer integration or additional safety requirements needed it:
`thermal_model.py`, `usage_model.py`, `demand_predictor.py`, `price_planner.py`,
`horizon_optimizer.py`, `shadow_planner.py`, `autonomy_model.py`,
`capability_model.py`, `controller.py`, `decision.py`, and `safety.py`.
Corresponding unit tests were adapted under `tests/test_dhw_*.py`.
`coordinator.py`, `price_source.py`, `config.py`, `const.py`, and `entities.py`
are PumpSteer integration code. WaterSteer's `actuator.py` was intentionally
excluded: this release never calls Home Assistant services to operate DHW
hardware.
