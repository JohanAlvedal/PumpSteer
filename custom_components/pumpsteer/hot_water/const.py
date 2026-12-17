"""Configuration keys and conservative defaults for hot water optimization."""

from datetime import timedelta

ENABLED = "hot_water_enabled"
TEMPERATURE_ENTITY = "hot_water_temperature_entity"
PRODUCTION_ENTITY = "hot_water_production_entity"
HYGIENE_ENTITY = "hot_water_hygiene_entity"
# Off (default): the production source must report every two hours.
# On: the source reports only on change and is trusted to turn unavailable.
PRODUCTION_CHANGE_DRIVEN = "hot_water_production_change_driven"

UPDATE_INTERVAL = timedelta(seconds=30)
STORAGE_VERSION = 1
STORAGE_SAVE_INTERVAL = timedelta(minutes=15)
MIN_TEMPERATURE_C = 0.0
MAX_TEMPERATURE_C = 95.0
# Measured DHW production power above this value counts as active production.
PRODUCTION_ACTIVE_THRESHOLD_W = 50.0

# How the published advisory signals are meant to be used. Missing or unknown
# values keep the original behavior (block only).
CONTROL_MODE = "hot_water_control_mode"
CONTROL_BLOCK_ONLY = "block_only"
# Also requests extra hot water for price-planned charges the heat pump does
# not take on its own. Extra hot water can engage an immersion heater.
CONTROL_BLOCK_AND_EXTRA = "block_and_extra"
# Plans when a plain electric water heater without its own smart control
# should heat. Its safe state is ON: the heater's own thermostat decides.
CONTROL_DIRECT = "direct_on_off"
CONTROL_MODES = (CONTROL_BLOCK_ONLY, CONTROL_BLOCK_AND_EXTRA, CONTROL_DIRECT)


def control_mode(config: dict) -> str:
    """Return the configured control mode, defaulting to block only."""
    value = config.get(CONTROL_MODE)
    return value if value in CONTROL_MODES else CONTROL_BLOCK_ONLY
