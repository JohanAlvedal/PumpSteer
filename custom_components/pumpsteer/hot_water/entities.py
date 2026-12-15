"""Small, stable entity surface for advisory hot water decisions."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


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
        return {
            "reason": data.get("reason"),
            "control_intent": data.get("control_intent"),
            "decision_timestamp": data.get("decision_timestamp"),
            "valid_until": data.get("valid_until"),
            "advisory_only": True,
            "physical_state_confirmed": False,
        }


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
                "advisory_only": True,
            }
        if self._key == "remaining":
            return {
                "basis": "estimated",
                "learning_status": data.get("learning_status"),
            }
        if self._key == "confidence":
            return {"meaning": "model confidence, not measured forecast accuracy"}
        return None


def binary_entities(coordinator: Any, entry: Any) -> list[HotWaterBinarySensor]:
    return [
        HotWaterBinarySensor(coordinator, entry, "block_requested"),
        HotWaterBinarySensor(coordinator, entry, "extra_requested"),
        HotWaterBinarySensor(coordinator, entry, "safety"),
    ]


def sensor_entities(coordinator: Any, entry: Any) -> list[HotWaterSensor]:
    return [
        HotWaterSensor(coordinator, entry, key)
        for key in ("temperature", "status", "remaining", "confidence")
    ]
