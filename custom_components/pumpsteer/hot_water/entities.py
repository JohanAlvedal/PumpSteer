"""Small, stable entity surface for advisory hot water decisions."""

from __future__ import annotations

from math import isfinite
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONTROL_DIRECT


def _round(value: Any, digits: int) -> float | None:
    """Round a finite number; anything unknown stays None, never zero."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not isfinite(value):
        return None
    return round(float(value), digits)


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _tristate(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


class _HotWaterEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: Any, entry: Any, key: str, domain: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{entry.entry_id}_dhw_{key}"
        self._attr_translation_key = key
        self._attr_name = f"PumpSteer DHW {key.replace('_', ' ').title()}"
        self.entity_id = f"{domain}.pumpsteer_dhw_{key}"
        self._attr_device_info = {
            "identifiers": {("pumpsteer", entry.entry_id)},
            "name": "PumpSteer",
        }

    @property
    def _data(self) -> dict[str, Any]:
        return self.coordinator.data or {}


class HotWaterBinarySensor(_HotWaterEntity, BinarySensorEntity):
    """Publish requests and safety without claiming physical confirmation."""

    def __init__(self, coordinator: Any, entry: Any, key: str) -> None:
        super().__init__(coordinator, entry, key, "binary_sensor")
        if key == "safety":
            self._attr_device_class = "problem"

    @property
    def is_on(self) -> bool:
        if self._key == "heating_requested":
            # Safe state is ON: only an explicit OFF decision turns it off.
            return self._data.get("heating_requested") is not False
        field = {
            "block_requested": "block",
            "extra_requested": "extra_hot_water",
            "safety": "safety_problem",
        }[self._key]
        return bool(self._data.get(field))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._data
        if self._key == "safety":
            return {"warnings": data.get("warnings", [])}
        attributes = {
            "reason": data.get("reason"),
            "control_intent": data.get("control_intent"),
            "decision_timestamp": data.get("decision_timestamp"),
            "valid_until": data.get("valid_until"),
            "advisory_only": True,
            "physical_state_confirmed": False,
        }
        if self._key == "heating_requested":
            # Automations must treat unavailable or unknown as ON as well.
            attributes["fail_safe_state"] = "on"
        return attributes


class HotWaterSensor(_HotWaterEntity, SensorEntity):
    """Report a compact view of the independent hot water planner."""

    _FIELDS = {
        "temperature": "temperature",
        "status": "status",
        "remaining": "remaining_minutes",
        "confidence": "confidence",
    }

    def __init__(self, coordinator: Any, entry: Any, key: str) -> None:
        super().__init__(coordinator, entry, key, "sensor")
        if key == "temperature":
            self._attr_device_class = "temperature"
            self._attr_native_unit_of_measurement = "°C"
            self._attr_state_class = "measurement"
        elif key == "remaining":
            self._attr_native_unit_of_measurement = "min"
        elif key == "confidence":
            self._attr_native_unit_of_measurement = "%"

    @property
    def native_value(self) -> Any:
        return self._data.get(self._FIELDS[self._key])

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self._data
        if self._key == "status":
            return {
                "reason": data.get("reason"),
                "explanation": data.get("explanation"),
                "next_charge": data.get("next_charge"),
                "price_plan_status": data.get("price_plan_status"),
                # Price source status; kept unchanged for existing automations.
                "price_reason": data.get("price_reason"),
                # Why the price planner chose or skipped a window.
                "price_plan_reason": data.get("price_plan_reason"),
                "learning_status": data.get("learning_status"),
                "hygiene_status": data.get("hygiene_status"),
                # How the advisory signals are meant to be used.
                "control_mode": self.coordinator.control_mode,
                "advisory_only": True,
                # Last stage in the decision chain that changed the result.
                "decision_stage": data.get("decision_stage"),
                # True, False or None; unknown production is never False.
                "production_active": _tristate(data.get("production_active")),
            }
        if self._key == "remaining":
            return {
                "basis": "estimated",
                "learning_status": data.get("learning_status"),
                "margin_source": data.get("margin_source"),
                "margin_reason": data.get("margin_reason"),
                "usage_adjusted": _tristate(data.get("usage_adjusted")),
            }
        if self._key == "confidence":
            return {
                "meaning": "model confidence, not measured forecast accuracy",
                "heating_rate_c_per_hour": _round(
                    data.get("heating_rate_c_per_hour"), 1
                ),
                # Learned passive loss, not the effective loss at this temperature.
                "passive_loss_c_per_hour": _round(
                    data.get("passive_loss_c_per_hour"), 2
                ),
                "loss_model": data.get("loss_model"),
                "passive_hours": _round(data.get("passive_hours"), 1),
                "passive_segment_count": _count(data.get("passive_segment_count")),
                "heating_segment_count": _count(data.get("heating_segment_count")),
                "validation_error_c": _round(data.get("validation_error_c"), 2),
                # Share of required observed days, not forecast accuracy.
                "usage_confidence": _count(data.get("usage_confidence")),
            }
        return None


def binary_entities(coordinator: Any, entry: Any) -> list[HotWaterBinarySensor]:
    entities = [
        HotWaterBinarySensor(coordinator, entry, "block_requested"),
        HotWaterBinarySensor(coordinator, entry, "extra_requested"),
        HotWaterBinarySensor(coordinator, entry, "safety"),
    ]
    # Only created in direct mode, so a heater can never be wired to a
    # signal that stays OFF in the heat pump modes.
    if getattr(coordinator, "control_mode", None) == CONTROL_DIRECT:
        entities.append(HotWaterBinarySensor(coordinator, entry, "heating_requested"))
    return entities


def sensor_entities(coordinator: Any, entry: Any) -> list[HotWaterSensor]:
    return [
        HotWaterSensor(coordinator, entry, key)
        for key in ("temperature", "status", "remaining", "confidence")
    ]
